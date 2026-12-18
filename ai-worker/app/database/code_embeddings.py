import logging
import math
import uuid
from collections.abc import Iterable, Sequence
from typing import Any

import psycopg
from psycopg import Connection
from psycopg_pool import PoolTimeout

from app.database.connection import Database
from app.embeddings.generator import (
    MAX_EMBEDDING_DIMENSION,
    MIN_EMBEDDING_DIMENSION,
    GeneratedEmbedding,
)

LOGGER = logging.getLogger(__name__)

_UPSERT_CODE_EMBEDDING_SQL = """
INSERT INTO code_embeddings (
    repository_id,
    code_chunk_id,
    embedding_model,
    embedding_dimension,
    embedding
)
VALUES (%s, %s, %s, %s, %s::vector)
ON CONFLICT (code_chunk_id, embedding_model) DO UPDATE
SET embedding_dimension = EXCLUDED.embedding_dimension,
    embedding = EXCLUDED.embedding;
"""

_DELETE_EMBEDDINGS_FOR_REPOSITORY_MODEL_SQL = """
DELETE FROM code_embeddings
WHERE repository_id = %s
  AND embedding_model = %s;
"""


class CodeEmbeddingPersistenceError(RuntimeError):
    """Raised when persisting or deleting code embeddings in PostgreSQL fails."""


class CodeEmbeddingValidationError(CodeEmbeddingPersistenceError):
    """Raised when a GeneratedEmbedding fails schema validation before persistence."""


def format_pgvector_literal(vector: Sequence[float]) -> str:
    """Serialize a sequence of finite floats into a pgvector text literal."""
    if not vector:
        raise CodeEmbeddingValidationError("Embedding vector must not be empty.")
    parts: list[str] = []
    for value in vector:
        num = float(value)
        if not math.isfinite(num):
            raise CodeEmbeddingValidationError("Embedding vector contains non-finite values.")
        parts.append(repr(num))
    return f"[{','.join(parts)}]"


def _validate_and_serialize(item: GeneratedEmbedding) -> tuple[Any, ...]:
    model_name = item.embedding_model.strip()
    if not model_name:
        raise CodeEmbeddingValidationError("embedding_model must not be blank.")
    if not (MIN_EMBEDDING_DIMENSION <= item.embedding_dimension <= MAX_EMBEDDING_DIMENSION):
        raise CodeEmbeddingValidationError(
            f"embedding_dimension must be between {MIN_EMBEDDING_DIMENSION} "
            f"and {MAX_EMBEDDING_DIMENSION}."
        )
    if len(item.vector) != item.embedding_dimension:
        raise CodeEmbeddingValidationError(
            f"Vector length ({len(item.vector)}) does not match "
            f"embedding_dimension ({item.embedding_dimension})."
        )
    vector_literal = format_pgvector_literal(item.vector)
    return (
        item.repository_id,
        item.code_chunk_id,
        model_name,
        item.embedding_dimension,
        vector_literal,
    )


def persist_code_embeddings(
    connection: Connection[Any],
    embeddings: Iterable[GeneratedEmbedding],
) -> int:
    """Batch-upsert generated code embeddings into code_embeddings inside one transaction."""
    rows = [_validate_and_serialize(item) for item in embeddings]
    if not rows:
        return 0

    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                cursor.executemany(_UPSERT_CODE_EMBEDDING_SQL, rows)
    except psycopg.Error as exc:
        LOGGER.exception("Failed to persist %d code embeddings.", len(rows))
        raise CodeEmbeddingPersistenceError(
            f"Failed to persist code embeddings: {exc}"
        ) from exc

    return len(rows)


class CodeEmbeddingStore:
    """Persists and manages pgvector embeddings in PostgreSQL's code_embeddings table."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def upsert_embeddings(self, embeddings: Iterable[GeneratedEmbedding]) -> int:
        """Batch-upsert embeddings inside a single transaction; returns upserted count."""
        embedding_list = list(embeddings)
        if not embedding_list:
            return 0
        try:
            with self._database.connection() as connection:
                return persist_code_embeddings(connection, embedding_list)
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception("Database error persisting code embeddings.")
            raise CodeEmbeddingPersistenceError(
                f"Database error persisting code embeddings: {exc}"
            ) from exc

    def delete_for_repository_model(
        self,
        repository_id: uuid.UUID,
        embedding_model: str,
    ) -> int:
        """Remove all embeddings for repository_id and embedding_model."""
        normalized_model = embedding_model.strip()
        if not normalized_model:
            raise ValueError("embedding_model must not be blank.")
        try:
            with self._database.connection() as connection:
                with connection.transaction():
                    with connection.cursor() as cursor:
                        cursor.execute(
                            _DELETE_EMBEDDINGS_FOR_REPOSITORY_MODEL_SQL,
                            (repository_id, normalized_model),
                        )
                        return max(0, cursor.rowcount)
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception(
                "Database error deleting embeddings for repository %s.",
                repository_id,
            )
            raise CodeEmbeddingPersistenceError(
                f"Database error deleting embeddings for repository {repository_id}: {exc}"
            ) from exc
