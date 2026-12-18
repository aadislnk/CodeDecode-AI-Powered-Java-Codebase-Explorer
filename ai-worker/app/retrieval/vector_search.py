import logging
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import PoolTimeout

from app.chunking.java_chunker import ChunkType
from app.config import settings
from app.database.code_embeddings import CodeEmbeddingValidationError, format_pgvector_literal
from app.database.connection import Database
from app.embeddings.generator import MAX_EMBEDDING_DIMENSION, MIN_EMBEDDING_DIMENSION

LOGGER = logging.getLogger(__name__)

DEFAULT_TOP_K = 10

_SEARCH_SIMILAR_CHUNKS_SQL = """
SELECT
    cc.id AS code_chunk_id,
    cc.repository_id AS repository_id,
    cc.source_file_id AS source_file_id,
    (1.0 - (ce.embedding <=> %s::vector)) AS similarity,
    cc.content AS content,
    cc.start_line AS start_line,
    cc.end_line AS end_line,
    cc.metadata AS metadata,
    sf.path AS file_path,
    cc.class_id AS class_id,
    c.qualified_name AS class_qualified_name,
    c.simple_name AS class_simple_name,
    c.kind AS class_kind
FROM code_embeddings AS ce
JOIN code_chunks AS cc
  ON cc.id = ce.code_chunk_id
 AND cc.repository_id = ce.repository_id
JOIN source_files AS sf
  ON sf.id = cc.source_file_id
 AND sf.repository_id = cc.repository_id
LEFT JOIN classes AS c
  ON c.id = cc.class_id
 AND c.repository_id = cc.repository_id
WHERE ce.repository_id = %s
  AND ce.embedding_model = %s
  AND ce.embedding_dimension = %s
  AND (%s::text[] IS NULL OR (cc.metadata ->> 'chunk_type') = ANY(%s::text[]))
  AND (%s::uuid IS NULL OR cc.source_file_id = %s::uuid)
  AND (%s::text IS NULL OR sf.path = %s::text)
  AND (%s::double precision IS NULL OR (1.0 - (ce.embedding <=> %s::vector)) >= %s::double precision)
ORDER BY ce.embedding <=> %s::vector ASC, cc.id ASC
LIMIT %s;
"""


class VectorSearchError(RuntimeError):
    """Base error raised during pgvector similarity search."""


class VectorSearchValidationError(VectorSearchError):
    """Raised when a query vector or search parameter is invalid."""


@dataclass(frozen=True, slots=True)
class SimilarCodeChunk:
    """Code chunk and associated metadata returned from vector similarity search."""

    code_chunk_id: uuid.UUID
    repository_id: uuid.UUID
    source_file_id: uuid.UUID
    similarity: float
    content: str
    chunk_type: str | None
    chunk_name: str | None
    file_path: str
    start_line: int | None
    end_line: int | None
    class_id: uuid.UUID | None
    class_qualified_name: str | None
    class_simple_name: str | None
    class_kind: str | None
    metadata: dict[str, Any]

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "SimilarCodeChunk":
        """Map a PostgreSQL dict_row result into a SimilarCodeChunk."""
        metadata = dict(row["metadata"] or {})
        raw_chunk_type = metadata.get("chunk_type")
        raw_chunk_name = metadata.get("chunk_name")
        return cls(
            code_chunk_id=row["code_chunk_id"],
            repository_id=row["repository_id"],
            source_file_id=row["source_file_id"],
            similarity=float(row["similarity"]),
            content=row["content"],
            chunk_type=str(raw_chunk_type) if raw_chunk_type is not None else None,
            chunk_name=str(raw_chunk_name) if raw_chunk_name is not None else None,
            file_path=row["file_path"],
            start_line=row["start_line"],
            end_line=row["end_line"],
            class_id=row["class_id"],
            class_qualified_name=row["class_qualified_name"],
            class_simple_name=row["class_simple_name"],
            class_kind=row["class_kind"],
            metadata=metadata,
        )


def _validate_query_vector(
    query_vector: Sequence[float],
    *,
    expected_dimension: int,
) -> str:
    if not (MIN_EMBEDDING_DIMENSION <= expected_dimension <= MAX_EMBEDDING_DIMENSION):
        raise VectorSearchValidationError(
            f"expected_dimension must be between {MIN_EMBEDDING_DIMENSION} "
            f"and {MAX_EMBEDDING_DIMENSION}."
        )
    if len(query_vector) != expected_dimension:
        raise VectorSearchValidationError(
            f"Query vector dimension ({len(query_vector)}) does not match "
            f"expected dimension ({expected_dimension})."
        )
    try:
        return format_pgvector_literal(query_vector)
    except CodeEmbeddingValidationError as exc:
        raise VectorSearchValidationError(str(exc)) from exc


def _normalize_chunk_types(
    chunk_types: Iterable[ChunkType | str] | None,
) -> list[str] | None:
    if chunk_types is None:
        return None
    normalized: list[str] = []
    for item in chunk_types:
        value = item.value if isinstance(item, ChunkType) else str(item).strip().upper()
        if not value:
            raise VectorSearchValidationError("chunk_types must not contain blank values.")
        if value not in normalized:
            normalized.append(value)
    return normalized if normalized else None


def search_similar_code_chunks(
    connection: Connection[Any],
    *,
    repository_id: uuid.UUID,
    query_vector: Sequence[float],
    top_k: int = DEFAULT_TOP_K,
    min_similarity: float | None = None,
    chunk_types: Iterable[ChunkType | str] | None = None,
    source_file_id: uuid.UUID | None = None,
    file_path: str | None = None,
    embedding_model: str = settings.EMBEDDING_MODEL_NAME,
    expected_dimension: int = settings.EMBEDDING_DIMENSION,
) -> list[SimilarCodeChunk]:
    """Query pgvector for the top-K most similar code chunks in repository_id."""
    if top_k <= 0:
        raise VectorSearchValidationError("top_k must be greater than zero.")
    if min_similarity is not None and not (-1.0 <= min_similarity <= 1.0):
        raise VectorSearchValidationError("min_similarity must be between -1.0 and 1.0.")

    normalized_model = embedding_model.strip()
    if not normalized_model:
        raise VectorSearchValidationError("embedding_model must not be blank.")

    normalized_path = file_path.strip() if file_path is not None else None
    if file_path is not None and not normalized_path:
        raise VectorSearchValidationError("file_path must not be blank when provided.")

    vector_literal = _validate_query_vector(
        query_vector,
        expected_dimension=expected_dimension,
    )
    normalized_types = _normalize_chunk_types(chunk_types)
    threshold = float(min_similarity) if min_similarity is not None else None

    params = (
        vector_literal,
        repository_id,
        normalized_model,
        expected_dimension,
        normalized_types,
        normalized_types,
        source_file_id,
        source_file_id,
        normalized_path,
        normalized_path,
        threshold,
        vector_literal,
        threshold,
        vector_literal,
        top_k,
    )

    try:
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(_SEARCH_SIMILAR_CHUNKS_SQL, params)
            rows = cursor.fetchall()
    except psycopg.Error as exc:
        LOGGER.exception("pgvector similarity search failed for repository %s.", repository_id)
        raise VectorSearchError(
            f"Vector similarity search failed for repository {repository_id}: {exc}"
        ) from exc

    return [SimilarCodeChunk.from_row(row) for row in rows]


class VectorSimilaritySearcher:
    """Executes cosine-similarity code chunk retrieval against PostgreSQL pgvector."""

    def __init__(
        self,
        database: Database,
        *,
        embedding_model: str = settings.EMBEDDING_MODEL_NAME,
        expected_dimension: int = settings.EMBEDDING_DIMENSION,
    ) -> None:
        normalized_model = embedding_model.strip()
        if not normalized_model:
            raise ValueError("embedding_model must not be blank.")
        if not (MIN_EMBEDDING_DIMENSION <= expected_dimension <= MAX_EMBEDDING_DIMENSION):
            raise ValueError(
                f"expected_dimension must be between {MIN_EMBEDDING_DIMENSION} "
                f"and {MAX_EMBEDDING_DIMENSION}."
            )

        self._database = database
        self._embedding_model = normalized_model
        self._expected_dimension = expected_dimension

    @property
    def embedding_model(self) -> str:
        """Return the embedding model name queried by this searcher."""
        return self._embedding_model

    @property
    def expected_dimension(self) -> int:
        """Return the vector dimension expected by this searcher."""
        return self._expected_dimension

    def search(
        self,
        *,
        repository_id: uuid.UUID,
        query_vector: Sequence[float],
        top_k: int = DEFAULT_TOP_K,
        min_similarity: float | None = None,
        chunk_types: Iterable[ChunkType | str] | None = None,
        source_file_id: uuid.UUID | None = None,
        file_path: str | None = None,
    ) -> list[SimilarCodeChunk]:
        """Search for the top-K most similar code chunks within repository_id."""
        try:
            with self._database.connection() as connection:
                return search_similar_code_chunks(
                    connection,
                    repository_id=repository_id,
                    query_vector=query_vector,
                    top_k=top_k,
                    min_similarity=min_similarity,
                    chunk_types=chunk_types,
                    source_file_id=source_file_id,
                    file_path=file_path,
                    embedding_model=self._embedding_model,
                    expected_dimension=self._expected_dimension,
                )
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception(
                "Database error during vector similarity search for repository %s.",
                repository_id,
            )
            raise VectorSearchError(
                f"Database error during vector similarity search for {repository_id}: {exc}"
            ) from exc
