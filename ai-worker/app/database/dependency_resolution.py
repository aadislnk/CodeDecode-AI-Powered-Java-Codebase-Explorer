import logging
import uuid
from collections.abc import Mapping
from typing import Any

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import PoolTimeout

from app.analysis.dependency_resolver import (
    DependencyRecordToResolve,
    DependencyResolutionSummary,
    IndexedClassEntry,
    ResolutionStatus,
    resolve_repository_dependency_batch,
)
from app.analysis.package_imports import PackageAndImportsResult
from app.database.connection import Database

LOGGER = logging.getLogger(__name__)

_LOAD_REPOSITORY_CLASSES_SQL = """
SELECT
    c.id AS class_id,
    c.source_file_id AS source_file_id,
    sf.path AS source_file_path,
    jp.package_name AS package_name,
    c.qualified_name AS qualified_name,
    c.simple_name AS simple_name
FROM classes AS c
JOIN source_files AS sf
  ON sf.id = c.source_file_id
 AND sf.repository_id = c.repository_id
LEFT JOIN java_packages AS jp
  ON jp.id = sf.package_id
 AND jp.repository_id = sf.repository_id
WHERE c.repository_id = %s
  AND (%s::text IS NULL OR sf.revision = %s::text);
"""

_LOAD_REPOSITORY_DEPENDENCIES_SQL = """
SELECT
    cd.id AS dependency_id,
    cd.source_class_id AS source_class_id,
    cd.target_qualified_name AS target_qualified_name,
    cd.target_class_id AS current_target_class_id
FROM class_dependencies AS cd
JOIN classes AS c
  ON c.id = cd.source_class_id
 AND c.repository_id = cd.repository_id
JOIN source_files AS sf
  ON sf.id = c.source_file_id
 AND sf.repository_id = c.repository_id
WHERE cd.repository_id = %s
  AND (%s::text IS NULL OR sf.revision = %s::text);
"""

_UPDATE_DEPENDENCY_TARGET_SQL = """
UPDATE class_dependencies
SET target_class_id = %s
WHERE id = %s
  AND repository_id = %s;
"""


class DependencyResolutionError(RuntimeError):
    """Raised when semantic dependency resolution fails due to a database error."""


def resolve_repository_dependencies(
    connection: Connection[Any],
    *,
    repository_id: uuid.UUID,
    revision: str | None = None,
    imports_by_file_path: Mapping[str, PackageAndImportsResult] | None = None,
) -> DependencyResolutionSummary:
    """Resolve class_dependencies.target_class_id within repository_id inside a transaction."""
    normalized_revision = revision.strip() if revision is not None else None
    if revision is not None and not normalized_revision:
        raise ValueError("revision must not be blank when provided.")

    try:
        with connection.transaction():
            with connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute(
                    _LOAD_REPOSITORY_CLASSES_SQL,
                    (repository_id, normalized_revision, normalized_revision),
                )
                classes = [
                    IndexedClassEntry(
                        class_id=row["class_id"],
                        source_file_id=row["source_file_id"],
                        source_file_path=row["source_file_path"],
                        package_name=row["package_name"],
                        qualified_name=row["qualified_name"],
                        simple_name=row["simple_name"],
                    )
                    for row in cursor.fetchall()
                ]

                cursor.execute(
                    _LOAD_REPOSITORY_DEPENDENCIES_SQL,
                    (repository_id, normalized_revision, normalized_revision),
                )
                dependencies = [
                    DependencyRecordToResolve(
                        dependency_id=row["dependency_id"],
                        source_class_id=row["source_class_id"],
                        target_qualified_name=row["target_qualified_name"],
                        current_target_class_id=row["current_target_class_id"],
                    )
                    for row in cursor.fetchall()
                ]

                matches = resolve_repository_dependency_batch(
                    classes,
                    dependencies,
                    imports_by_file_path=imports_by_file_path,
                )

                current_by_id = {
                    dep.dependency_id: dep.current_target_class_id for dep in dependencies
                }
                updates = [
                    (match.target_class_id, match.dependency_id, repository_id)
                    for match in matches
                    if current_by_id.get(match.dependency_id) != match.target_class_id
                ]
                if updates:
                    cursor.executemany(_UPDATE_DEPENDENCY_TARGET_SQL, updates)
    except psycopg.Error as exc:
        LOGGER.exception(
            "Failed to resolve class dependencies for repository %s.",
            repository_id,
        )
        raise DependencyResolutionError(
            f"Failed to resolve class dependencies for repository {repository_id}: {exc}"
        ) from exc

    resolved_count = sum(1 for m in matches if m.status == ResolutionStatus.RESOLVED)
    unresolved_count = sum(1 for m in matches if m.status == ResolutionStatus.UNRESOLVED)
    ambiguous_count = sum(1 for m in matches if m.status == ResolutionStatus.AMBIGUOUS)

    return DependencyResolutionSummary(
        repository_id=repository_id,
        total_dependencies=len(dependencies),
        resolved_count=resolved_count,
        unresolved_count=unresolved_count,
        ambiguous_count=ambiguous_count,
        updated_count=len(updates),
    )


class DependencyResolutionStore:
    """Executes repository-scoped dependency resolution against PostgreSQL."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def resolve_for_repository(
        self,
        repository_id: uuid.UUID,
        *,
        revision: str | None = None,
        imports_by_file_path: Mapping[str, PackageAndImportsResult] | None = None,
    ) -> DependencyResolutionSummary:
        """Resolve class_dependencies.target_class_id for repository_id."""
        try:
            with self._database.connection() as connection:
                return resolve_repository_dependencies(
                    connection,
                    repository_id=repository_id,
                    revision=revision,
                    imports_by_file_path=imports_by_file_path,
                )
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception(
                "Database error resolving dependencies for repository %s.",
                repository_id,
            )
            raise DependencyResolutionError(
                f"Database error resolving dependencies for repository {repository_id}: {exc}"
            ) from exc
