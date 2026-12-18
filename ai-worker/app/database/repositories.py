import uuid
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from app.database.connection import Database

_GET_REPOSITORY_BY_ID_SQL = """
SELECT
    id,
    name,
    full_name,
    clone_url,
    default_branch
FROM repositories
WHERE id = %s;
"""

_UPDATE_LAST_INDEXED_REVISION_SQL = """
UPDATE repositories
SET last_indexed_revision = %s,
    updated_at = now()
WHERE id = %s;
"""


@dataclass(frozen=True, slots=True)
class RepositoryRecord:
    """Repository metadata loaded from PostgreSQL for worker operations."""

    id: uuid.UUID
    name: str
    full_name: str
    clone_url: str
    default_branch: str | None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "RepositoryRecord":
        """Map a PostgreSQL dict_row result into a RepositoryRecord."""
        return cls(
            id=row["id"],
            name=row["name"],
            full_name=row["full_name"],
            clone_url=row["clone_url"],
            default_branch=row["default_branch"],
        )


def get_repository_by_id(
    connection: Connection[Any],
    repository_id: uuid.UUID,
) -> RepositoryRecord | None:
    """Fetch repository metadata by ID from PostgreSQL."""
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(_GET_REPOSITORY_BY_ID_SQL, (repository_id,))
        row = cursor.fetchone()

    if row is None:
        return None
    return RepositoryRecord.from_row(row)


class RepositoryStore:
    """Reads and updates repository metadata in PostgreSQL using the worker connection pool."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def get_by_id(self, repository_id: uuid.UUID) -> RepositoryRecord | None:
        """Return repository metadata for repository_id, or None if not found."""
        with self._database.connection() as connection:
            return get_repository_by_id(connection, repository_id)

    def update_last_indexed_revision(self, repository_id: uuid.UUID, revision: str) -> None:
        """Record the most recently indexed commit revision on the repository."""
        normalized = revision.strip()
        if not normalized:
            raise ValueError("revision must not be blank.")
        with self._database.connection() as connection:
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute(_UPDATE_LAST_INDEXED_REVISION_SQL, (normalized, repository_id))
