import logging
import uuid
from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from app.analysis import (
    DependencyResolutionSummary,
    JavaAnalysisPipeline,
    PackageAndImportsResult,
    RepositoryAnalysisResult,
)
from app.chunking import ChunkType, CodeChunk, JavaCodeChunker
from app.config import settings
from app.database import (
    ClaimedIndexingJob,
    CodeChunkStore,
    CodeEmbeddingStore,
    DependencyResolutionStore,
    JavaIndexPersistenceResult,
    JavaIndexStore,
    PersistedCodeChunk,
    RepositoryRecord,
    RepositoryStore,
)
from app.embeddings import (
    CodeChunkEmbeddingGenerator,
    EmbeddingFailure,
    EmbeddingInputChunk,
    get_embedding_generator,
)
from app.parser import JavaAnalysisIssue
from app.repository import (
    CloneResult,
    DiscoveryStats,
    JavaFileDiscoverer,
    JobWorkspace,
    RepositoryNotFoundError,
    WorkspaceManager,
    clone_public_github_repository,
)

LOGGER = logging.getLogger(__name__)


class IndexingOutcome(StrEnum):
    """Overall outcome of a repository indexing run."""

    SUCCEEDED = "succeeded"
    SUCCEEDED_WITH_WARNINGS = "succeeded_with_warnings"
    FAILED = "failed"


class RepositoryIndexingFailedError(RuntimeError):
    """Raised when a repository indexing run fails completely."""


@dataclass(frozen=True, slots=True)
class RepositoryIndexingResult:
    """Consolidated result of cloning, analyzing, persisting, chunking, embedding, and resolving."""

    job_id: uuid.UUID
    revision: str
    outcome: IndexingOutcome
    repository: RepositoryRecord
    workspace: JobWorkspace
    clone_result: CloneResult
    discovered_files: list[Path]
    discovery_stats: DiscoveryStats
    discovered_file_count: int
    analyzed_file_count: int
    partially_analyzed_file_count: int
    failed_file_count: int
    persisted_file_count: int
    persisted_class_count: int
    persistence_result: JavaIndexPersistenceResult
    dependency_resolution: DependencyResolutionSummary
    chunks_generated_count: int = 0
    chunks_persisted_count: int = 0
    chunk_counts_by_type: dict[ChunkType, int] = field(default_factory=dict)
    chunks_submitted_for_embedding_count: int = 0
    embeddings_generated_count: int = 0
    embeddings_persisted_count: int = 0
    embedding_failure_count: int = 0
    embedding_failures: tuple[EmbeddingFailure, ...] = ()
    analysis_issues: tuple[JavaAnalysisIssue, ...] = ()
    failed_analysis_files: tuple[Path, ...] = ()


class RepositoryIndexingPipeline:
    """Executes the ordered stages of indexing a repository inside an isolated workspace."""

    def __init__(
        self,
        repository_store: RepositoryStore,
        discoverer: JavaFileDiscoverer,
        analysis_pipeline: JavaAnalysisPipeline,
        index_store: JavaIndexStore,
        dependency_resolution_store: DependencyResolutionStore,
        *,
        chunker: JavaCodeChunker | None = None,
        chunk_store: CodeChunkStore | None = None,
        embedding_generator: CodeChunkEmbeddingGenerator | None = None,
        embedding_store: CodeEmbeddingStore | None = None,
        clone_timeout_seconds: float = settings.GITHUB_CLONE_TIMEOUT_SECONDS,
        git_executable: str = "git",
    ) -> None:
        if clone_timeout_seconds <= 0:
            raise ValueError("clone_timeout_seconds must be greater than zero.")
        if not git_executable.strip():
            raise ValueError("git_executable must not be blank.")

        self._repository_store = repository_store
        self._discoverer = discoverer
        self._analysis_pipeline = analysis_pipeline
        self._index_store = index_store
        self._dependency_resolution_store = dependency_resolution_store
        self._chunker = chunker if chunker is not None else JavaCodeChunker()
        self._chunk_store = chunk_store
        self._embedding_generator = embedding_generator
        self._embedding_store = embedding_store
        self._clone_timeout_seconds = float(clone_timeout_seconds)
        self._git_executable = git_executable

    def run(
        self,
        job: ClaimedIndexingJob,
        workspace_manager: WorkspaceManager,
    ) -> RepositoryIndexingResult:
        """Run clone -> discovery -> parse/extract -> persist -> chunk -> embed -> resolve."""
        record = self._repository_store.get_by_id(job.repository_id)
        if record is None:
            raise RepositoryNotFoundError(f"Repository {job.repository_id} was not found.")

        workspace = workspace_manager.create_workspace(job.id)
        clone_result = clone_public_github_repository(
            record,
            workspace.repository_dir,
            timeout_seconds=self._clone_timeout_seconds,
            git_executable=self._git_executable,
        )

        discovery_result = self._discoverer.discover_with_stats(clone_result.destination)
        analysis_result = self._analysis_pipeline.analyze_files(
            clone_result.destination,
            discovery_result.files,
        )

        if discovery_result.stats.discovered_count > 0 and not analysis_result.extracted_files:
            raise RepositoryIndexingFailedError(
                f"All {discovery_result.stats.discovered_count} discovered Java files failed analysis."
            )

        persistence_result = self._index_store.persist_repository_index(
            repository_id=record.id,
            revision=clone_result.revision,
            files=analysis_result.extracted_files,
            prune_missing_files=True,
        )

        chunks_generated, persisted_chunks, chunk_counts_by_type = (
            self._generate_and_persist_chunks(
                repository_id=record.id,
                analysis_result=analysis_result,
                persistence_result=persistence_result,
            )
        )

        submitted_count, emb_generated, emb_persisted, emb_failures = (
            self._generate_and_persist_embeddings(persisted_chunks)
        )

        imports_by_file_path: dict[str, PackageAndImportsResult] = {
            item.relative_path.as_posix(): item.package_and_imports
            for item in analysis_result.extracted_files
        }
        dependency_resolution = self._dependency_resolution_store.resolve_for_repository(
            record.id,
            revision=clone_result.revision,
            imports_by_file_path=imports_by_file_path,
        )
        self._repository_store.update_last_indexed_revision(record.id, clone_result.revision)

        outcome = _determine_outcome(analysis_result, emb_failures)
        LOGGER.info(
            "Indexed repository %s at %s (outcome=%s, discovered=%d, persisted_files=%d, "
            "classes=%d, chunks=%d, embeddings=%d/%d, resolved_deps=%d/%d, issues=%d).",
            record.full_name,
            clone_result.revision,
            outcome.value,
            discovery_result.stats.discovered_count,
            persistence_result.source_files_persisted,
            persistence_result.classes_persisted,
            len(persisted_chunks),
            emb_persisted,
            submitted_count,
            dependency_resolution.resolved_count,
            dependency_resolution.total_dependencies,
            len(analysis_result.issues),
        )

        return RepositoryIndexingResult(
            job_id=job.id,
            revision=clone_result.revision,
            outcome=outcome,
            repository=record,
            workspace=workspace,
            clone_result=clone_result,
            discovered_files=discovery_result.files,
            discovery_stats=discovery_result.stats,
            discovered_file_count=discovery_result.stats.discovered_count,
            analyzed_file_count=len(analysis_result.extracted_files),
            partially_analyzed_file_count=len(analysis_result.partial_files),
            failed_file_count=len(analysis_result.failed_files),
            persisted_file_count=persistence_result.source_files_persisted,
            persisted_class_count=persistence_result.classes_persisted,
            persistence_result=persistence_result,
            dependency_resolution=dependency_resolution,
            chunks_generated_count=chunks_generated,
            chunks_persisted_count=len(persisted_chunks),
            chunk_counts_by_type=chunk_counts_by_type,
            chunks_submitted_for_embedding_count=submitted_count,
            embeddings_generated_count=emb_generated,
            embeddings_persisted_count=emb_persisted,
            embedding_failure_count=len(emb_failures),
            embedding_failures=emb_failures,
            analysis_issues=analysis_result.issues,
            failed_analysis_files=analysis_result.failed_files,
        )

    def _generate_and_persist_chunks(
        self,
        *,
        repository_id: uuid.UUID,
        analysis_result: RepositoryAnalysisResult,
        persistence_result: JavaIndexPersistenceResult,
    ) -> tuple[int, tuple[PersistedCodeChunk, ...], dict[ChunkType, int]]:
        persisted_by_path = {
            entry.relative_path: entry for entry in persistence_result.persisted_files
        }
        chunks_by_source_file_id: dict[uuid.UUID, list[CodeChunk]] = {}
        type_counts: Counter[ChunkType] = Counter()
        total_generated = 0

        for extracted in analysis_result.extracted_files:
            persisted = persisted_by_path.get(extracted.relative_path.as_posix())
            if persisted is None:
                continue
            file_chunks = self._chunker.chunk_file(
                repository_id=repository_id,
                source_file_id=persisted.source_file_id,
                extracted=extracted,
                class_ids_by_nested_name=persisted.class_ids_by_nested_name,
            )
            chunks_by_source_file_id[persisted.source_file_id] = file_chunks
            total_generated += len(file_chunks)
            for chunk in file_chunks:
                type_counts[chunk.chunk_type] += 1

        persisted_chunks: list[PersistedCodeChunk] = []
        if self._chunk_store is not None and chunks_by_source_file_id:
            persisted_chunks = self._chunk_store.replace_chunks_for_repository(
                repository_id=repository_id,
                chunks_by_source_file_id=chunks_by_source_file_id,
            )

        return total_generated, tuple(persisted_chunks), dict(type_counts)

    def _generate_and_persist_embeddings(
        self,
        persisted_chunks: tuple[PersistedCodeChunk, ...],
    ) -> tuple[int, int, int, tuple[EmbeddingFailure, ...]]:
        if self._embedding_store is None or not persisted_chunks:
            return 0, 0, 0, ()

        generator = (
            self._embedding_generator
            if self._embedding_generator is not None
            else get_embedding_generator()
        )
        inputs = [
            EmbeddingInputChunk(
                code_chunk_id=chunk.code_chunk_id,
                repository_id=chunk.repository_id,
                content=chunk.content,
            )
            for chunk in persisted_chunks
        ]
        batch_result = generator.generate_batch(inputs)
        if batch_result.failures:
            for failure in batch_result.failures:
                LOGGER.warning(
                    "Failed to generate embedding for code chunk %s: %s",
                    failure.code_chunk_id,
                    failure.error,
                )

        persisted_count = 0
        if batch_result.embeddings:
            persisted_count = self._embedding_store.upsert_embeddings(batch_result.embeddings)

        return (
            batch_result.processed_count,
            batch_result.succeeded_count,
            persisted_count,
            batch_result.failures,
        )


def _determine_outcome(
    analysis_result: RepositoryAnalysisResult,
    embedding_failures: tuple[EmbeddingFailure, ...],
) -> IndexingOutcome:
    if analysis_result.has_errors or embedding_failures:
        return IndexingOutcome.SUCCEEDED_WITH_WARNINGS
    return IndexingOutcome.SUCCEEDED
