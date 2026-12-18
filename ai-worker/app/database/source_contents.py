import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import PoolTimeout

from app.database.connection import Database

LOGGER = logging.getLogger(__name__)

_UPSERT_SOURCE_FILE_CONTENT_SQL = """
INSERT INTO source_file_contents (
    source_file_id,
    repository_id,
    content,
    content_hash
)
VALUES (%s, %s, %s, %s)
ON CONFLICT (source_file_id) DO UPDATE
SET content = EXCLUDED.content,
    content_hash = EXCLUDED.content_hash,
    updated_at = now()
WHERE source_file_contents.content_hash IS DISTINCT FROM EXCLUDED.content_hash
   OR source_file_contents.repository_id IS DISTINCT FROM EXCLUDED.repository_id;
"""

_GET_SOURCE_FILE_CONTENT_SQL = """
SELECT
    source_file_id,
    repository_id,
    content,
    content_hash,
    created_at,
    updated_at
FROM source_file_contents
WHERE source_file_id = %s
  AND repository_id = %s;
"""


class SourceContentError(RuntimeError):
    """Raised when source content persistence or retrieval fails."""


@dataclass(frozen=True, slots=True)
class SourceFileContentRecord:
    """Original UTF-8 source content retained for an indexed source file."""

    source_file_id: uuid.UUID
    repository_id: uuid.UUID
    content: str
    content_hash: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "SourceFileContentRecord":
        """Map a PostgreSQL dict_row result into a SourceFileContentRecord."""
        return cls(
            source_file_id=row["source_file_id"],
            repository_id=row["repository_id"],
            content=row["content"],
            content_hash=row["content_hash"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


def compute_content_hash(content: str) -> str:
    """Compute the canonical SHA-256 hex digest of UTF-8 source text."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def upsert_source_file_content(
    cursor: Any,
    *,
    source_file_id: uuid.UUID,
    repository_id: uuid.UUID,
    content: str,
    content_hash: str | None = None,
) -> str:
    """Upsert original UTF-8 source content for source_file_id using an active cursor."""
    resolved_hash = content_hash.strip() if content_hash is not None else compute_content_hash(content)
    if not resolved_hash:
        resolved_hash = compute_content_hash(content)

    cursor.execute(
        _UPSERT_SOURCE_FILE_CONTENT_SQL,
        (source_file_id, repository_id, content, resolved_hash),
    )
    return resolved_hash


def get_source_file_content(
    connection: Connection[Any],
    *,
    source_file_id: uuid.UUID,
    repository_id: uuid.UUID,
) -> SourceFileContentRecord | None:
    """Retrieve retained source content scoped by both source_file_id and repository_id."""
    try:
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(_GET_SOURCE_FILE_CONTENT_SQL, (source_file_id, repository_id))
            row = cursor.fetchone()
    except psycopg.Error as exc:
        LOGGER.exception(
            "Failed to retrieve source content for file %s in repository %s.",
            source_file_id,
            repository_id,
        )
        raise SourceContentError(
            f"Failed to retrieve source content for file {source_file_id}: {exc}"
        ) from exc

    if row is None:
        return None
    return SourceFileContentRecord.from_row(row)


class SourceFileContentStore:
    """Retrieves retained Java source content from PostgreSQL."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def get_by_source_file_id(
        self,
        source_file_id: uuid.UUID,
        repository_id: uuid.UUID,
    ) -> SourceFileContentRecord | None:
        """Return retained source content for source_file_id within repository_id."""
        try:
            with self._database.connection() as connection:
                return get_source_file_content(
                    connection,
                    source_file_id=source_file_id,
                    repository_id=repository_id,
                )
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception(
                "Database error retrieving source content for file %s.",
                source_file_id,
            )
            raise SourceContentError(
                f"Database error retrieving source content for file {source_file_id}: {exc}"
            ) from exc
