import logging
import uuid
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg_pool import PoolTimeout

from app.database import ClaimedIndexingJob, JobLifecycleUpdater
from app.retrieval import (
    DEFAULT_TOP_K,
    SemanticCodeSearcher,
    SemanticSearchValidationError,
    SimilarCodeChunk,
)

LOGGER = logging.getLogger(__name__)

SEMANTIC_SEARCH_JOB_TYPE = "semantic_search"


class SemanticSearchPayloadError(ValueError):
    """Raised when a semantic_search job payload is invalid."""


@dataclass(frozen=True, slots=True)
class SemanticSearchPayload:
    """Validated payload extracted from a semantic_search job."""

    repository_id: uuid.UUID
    query: str
    top_k: int
    min_similarity: float | None
    chunk_types: tuple[str, ...] | None
    source_file_id: uuid.UUID | None


def _parse_optional_uuid(value: object, *, field_name: str) -> uuid.UUID | None:
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value).strip())
    except (ValueError, TypeError) as exc:
        raise SemanticSearchPayloadError(
            f"Payload field '{field_name}' must be a valid UUID."
        ) from exc


def parse_semantic_search_payload(job: ClaimedIndexingJob) -> SemanticSearchPayload:
    """Validate and extract SemanticSearchPayload from a claimed indexing job."""
    if job.job_type != SEMANTIC_SEARCH_JOB_TYPE:
        raise SemanticSearchPayloadError(
            f"Expected job_type '{SEMANTIC_SEARCH_JOB_TYPE}', got '{job.job_type}'."
        )

    payload = job.payload or {}
    raw_query = payload.get("query")
    if not isinstance(raw_query, str) or not raw_query.strip():
        raise SemanticSearchPayloadError("Payload field 'query' must be a non-empty string.")

    raw_top_k = payload.get("top_k", DEFAULT_TOP_K)
    try:
        top_k = int(raw_top_k)
    except (TypeError, ValueError) as exc:
        raise SemanticSearchPayloadError("Payload field 'top_k' must be an integer.") from exc
    if not (1 <= top_k <= 50):
        raise SemanticSearchPayloadError("Payload field 'top_k' must be between 1 and 50.")

    raw_min_sim = payload.get("min_similarity")
    min_similarity: float | None = None
    if raw_min_sim is not None:
        try:
            min_similarity = float(raw_min_sim)
        except (TypeError, ValueError) as exc:
            raise SemanticSearchPayloadError(
                "Payload field 'min_similarity' must be a number."
            ) from exc

    raw_types = payload.get("chunk_types")
    chunk_types: tuple[str, ...] | None = None
    if raw_types is not None:
        if not isinstance(raw_types, list):
            raise SemanticSearchPayloadError("Payload field 'chunk_types' must be a list.")
        normalized = tuple(
            str(item).strip().upper() for item in raw_types if str(item).strip()
        )
        chunk_types = normalized if normalized else None

    source_file_id = _parse_optional_uuid(
        payload.get("source_file_id"),
        field_name="source_file_id",
    )

    return SemanticSearchPayload(
        repository_id=job.repository_id,
        query=raw_query.strip(),
        top_k=top_k,
        min_similarity=min_similarity,
        chunk_types=chunk_types,
        source_file_id=source_file_id,
    )


def _serialize_chunk(chunk: SimilarCodeChunk) -> dict[str, Any]:
    return {
        "codeChunkId": str(chunk.code_chunk_id),
        "repositoryId": str(chunk.repository_id),
        "sourceFileId": str(chunk.source_file_id),
        "similarity": round(chunk.similarity, 6),
        "content": chunk.content,
        "chunkType": chunk.chunk_type,
        "chunkName": chunk.chunk_name,
        "filePath": chunk.file_path,
        "startLine": chunk.start_line,
        "endLine": chunk.end_line,
        "classId": str(chunk.class_id) if chunk.class_id is not None else None,
        "classQualifiedName": chunk.class_qualified_name,
        "classSimpleName": chunk.class_simple_name,
        "classKind": chunk.class_kind,
    }


class SemanticSearchProcessor:
    """Processes claimed semantic_search jobs using SemanticCodeSearcher."""

    def __init__(
        self,
        semantic_searcher: SemanticCodeSearcher,
        lifecycle_updater: JobLifecycleUpdater,
    ) -> None:
        self._semantic_searcher = semantic_searcher
        self._lifecycle = lifecycle_updater

    def __call__(self, job: ClaimedIndexingJob) -> None:
        """Allow the processor instance to be invoked directly by JobDispatcher."""
        self.handle_job(job)

    def handle_job(self, job: ClaimedIndexingJob) -> None:
        """Execute semantic search and persist structured results onto the job record."""
        try:
            parsed = parse_semantic_search_payload(job)
            search_result = self._semantic_searcher.search(
                repository_id=parsed.repository_id,
                query=parsed.query,
                top_k=parsed.top_k,
                min_similarity=parsed.min_similarity,
                chunk_types=parsed.chunk_types,
                source_file_id=parsed.source_file_id,
            )
            payload = {
                "totalResults": search_result.total_results,
                "results": [_serialize_chunk(item) for item in search_result.results],
            }
            self._record_success(job, payload)
        except (SemanticSearchPayloadError, SemanticSearchValidationError) as exc:
            LOGGER.warning("Non-retryable failure for semantic search job %s: %s", job.id, exc)
            self._record_failure(job, str(exc), retryable=False)
        except Exception as exc:
            LOGGER.exception("Unexpected error processing semantic search job %s.", job.id)
            self._record_failure(
                job,
                f"Semantic search failed: {type(exc).__name__}",
                retryable=True,
            )

    def _record_success(self, job: ClaimedIndexingJob, result: dict[str, Any]) -> None:
        try:
            updated = self._lifecycle.mark_succeeded_with_result(
                job.id,
                job.claim_token,
                result,
            )
            if not updated:
                LOGGER.warning(
                    "Skipped completing search job %s because claim token %s is invalid.",
                    job.id,
                    job.claim_token,
                )
        except (PoolTimeout, psycopg.Error):
            LOGGER.exception("Failed to record result for search job %s.", job.id)

    def _record_failure(
        self,
        job: ClaimedIndexingJob,
        error_message: str,
        *,
        retryable: bool,
    ) -> None:
        try:
            outcome = self._lifecycle.record_failure(
                job.id,
                job.claim_token,
                error_message,
                retryable=retryable,
            )
            if outcome is None:
                LOGGER.warning(
                    "Skipped failing search job %s because claim token %s is invalid.",
                    job.id,
                    job.claim_token,
                )
        except (PoolTimeout, psycopg.Error):
            LOGGER.exception("Failed to record failure for search job %s.", job.id)
