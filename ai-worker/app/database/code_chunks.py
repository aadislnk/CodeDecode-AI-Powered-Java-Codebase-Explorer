import logging
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout

from app.chunking.java_chunker import CodeChunk
from app.database.connection import Database

LOGGER = logging.getLogger(__name__)

_DELETE_CHUNKS_FOR_SOURCE_FILE_SQL = """
DELETE FROM code_chunks
WHERE source_file_id = %s
  AND repository_id = %s;
"""

_INSERT_CODE_CHUNK_SQL = """
INSERT INTO code_chunks (
    repository_id,
    source_file_id,
    class_id,
    chunk_index,
    content,
    content_hash,
    start_line,
    end_line,
    metadata
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
RETURNING id;
"""


class CodeChunkPersistenceError(RuntimeError):
    """Raised when persisting code chunks to PostgreSQL fails."""


@dataclass(frozen=True, slots=True)
class PersistedCodeChunk:
    """Persisted code_chunks record with its database-assigned ID and metadata."""

    code_chunk_id: uuid.UUID
    repository_id: uuid.UUID
    source_file_id: uuid.UUID
    class_id: uuid.UUID | None
    chunk_index: int
    content: str
    content_hash: str
    start_line: int
    end_line: int
    metadata: dict[str, Any]


def _replace_file_chunks_with_cursor(
    cursor: Any,
    *,
    repository_id: uuid.UUID,
    source_file_id: uuid.UUID,
    chunks: Iterable[CodeChunk],
) -> list[PersistedCodeChunk]:
    chunk_list = list(chunks)
    cursor.execute(_DELETE_CHUNKS_FOR_SOURCE_FILE_SQL, (source_file_id, repository_id))
    if not chunk_list:
        return []

    rows = [
        (
            repository_id,
            source_file_id,
            chunk.class_id,
            chunk.chunk_index,
            chunk.content,
            chunk.content_hash,
            chunk.start_line,
            chunk.end_line,
            Jsonb(chunk.metadata),
        )
        for chunk in chunk_list
    ]
    cursor.executemany(_INSERT_CODE_CHUNK_SQL, rows, returning=True)

    persisted: list[PersistedCodeChunk] = []
    chunk_iter = iter(chunk_list)
    while True:
        row = cursor.fetchone()
        if row is not None:
            chunk = next(chunk_iter)
            persisted.append(
                PersistedCodeChunk(
                    code_chunk_id=row[0],
                    repository_id=repository_id,
                    source_file_id=source_file_id,
                    class_id=chunk.class_id,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    content_hash=chunk.content_hash,
                    start_line=chunk.start_line,
                    end_line=chunk.end_line,
                    metadata=chunk.metadata,
                )
            )
        if not cursor.nextset():
            break

    if len(persisted) != len(chunk_list):
        raise CodeChunkPersistenceError(
            f"Inserted {len(chunk_list)} code chunks but database returned {len(persisted)} IDs."
        )

    return persisted


def persist_code_chunks_for_file(
    connection: Connection[Any],
    *,
    repository_id: uuid.UUID,
    source_file_id: uuid.UUID,
    chunks: Iterable[CodeChunk],
) -> list[PersistedCodeChunk]:
    """Atomically replace all code_chunks for source_file_id and return persisted records."""
    chunk_list = list(chunks)
    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                return _replace_file_chunks_with_cursor(
                    cursor,
                    repository_id=repository_id,
                    source_file_id=source_file_id,
                    chunks=chunk_list,
                )
    except psycopg.Error as exc:
        LOGGER.exception(
            "Failed to persist code chunks for source_file %s in repository %s.",
            source_file_id,
            repository_id,
        )
        raise CodeChunkPersistenceError(
            f"Failed to persist code chunks for source_file {source_file_id}: {exc}"
        ) from exc


class CodeChunkStore:
    """Persists Java-aware code chunks into PostgreSQL's code_chunks table."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def replace_chunks_for_file(
        self,
        *,
        repository_id: uuid.UUID,
        source_file_id: uuid.UUID,
        chunks: Iterable[CodeChunk],
    ) -> list[PersistedCodeChunk]:
        """Replace all code chunks for a single source file inside a transaction."""
        try:
            with self._database.connection() as connection:
                return persist_code_chunks_for_file(
                    connection,
                    repository_id=repository_id,
                    source_file_id=source_file_id,
                    chunks=chunks,
                )
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception(
                "Database error persisting code chunks for source_file %s.",
                source_file_id,
            )
            raise CodeChunkPersistenceError(
                f"Database error persisting code chunks for source_file {source_file_id}: {exc}"
            ) from exc

    def replace_chunks_for_repository(
        self,
        *,
        repository_id: uuid.UUID,
        chunks_by_source_file_id: Mapping[uuid.UUID, Iterable[CodeChunk]],
    ) -> list[PersistedCodeChunk]:
        """Atomically replace code chunks for multiple source files and return persisted rows."""
        all_persisted: list[PersistedCodeChunk] = []
        try:
            with self._database.connection() as connection:
                with connection.transaction():
                    with connection.cursor() as cursor:
                        for source_file_id, file_chunks in chunks_by_source_file_id.items():
                            all_persisted.extend(
                                _replace_file_chunks_with_cursor(
                                    cursor,
                                    repository_id=repository_id,
                                    source_file_id=source_file_id,
                                    chunks=file_chunks,
                                )
                            )
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception(
                "Database error persisting repository code chunks for %s.",
                repository_id,
            )
            raise CodeChunkPersistenceError(
                f"Database error persisting repository code chunks for {repository_id}: {exc}"
            ) from exc
        return all_persisted
