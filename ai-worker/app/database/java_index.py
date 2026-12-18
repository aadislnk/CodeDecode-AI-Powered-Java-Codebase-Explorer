import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout

from app.analysis.dependencies import DependenciesResult, DependencyType
from app.analysis.members import ConstructorMember, FieldMember, MembersResult, MethodMember
from app.analysis.package_imports import PackageAndImportsResult
from app.analysis.type_declarations import TypeDeclaration, TypeDeclarationsResult
from app.database.connection import Database
from app.database.source_contents import compute_content_hash, upsert_source_file_content

LOGGER = logging.getLogger(__name__)

_DEPENDENCY_KIND_MAP: dict[DependencyType, str] = {
    DependencyType.EXTENDS: "extends",
    DependencyType.IMPLEMENTS: "implements",
    DependencyType.FIELD_TYPE: "field_type",
    DependencyType.METHOD_RETURN_TYPE: "return_type",
    DependencyType.METHOD_PARAMETER_TYPE: "parameter_type",
    DependencyType.CONSTRUCTOR_PARAMETER_TYPE: "parameter_type",
}

_UPSERT_PACKAGE_SQL = """
INSERT INTO java_packages (repository_id, package_name)
VALUES (%s, %s)
ON CONFLICT (repository_id, package_name) DO UPDATE
SET package_name = EXCLUDED.package_name
RETURNING id;
"""

_UPSERT_SOURCE_FILE_SQL = """
INSERT INTO source_files (
    repository_id,
    revision,
    path,
    content_hash,
    language,
    size_bytes,
    package_id
)
VALUES (%s, %s, %s, %s, 'java', %s, %s)
ON CONFLICT (repository_id, revision, path) DO UPDATE
SET content_hash = EXCLUDED.content_hash,
    language = EXCLUDED.language,
    size_bytes = EXCLUDED.size_bytes,
    package_id = EXCLUDED.package_id,
    updated_at = now()
RETURNING id;
"""

_DELETE_CLASSES_FOR_SOURCE_FILE_SQL = """
DELETE FROM classes
WHERE source_file_id = %s
  AND repository_id = %s;
"""

_PRUNE_STALE_SOURCE_FILES_SQL = """
DELETE FROM source_files
WHERE repository_id = %s
  AND revision = %s
  AND NOT (path = ANY(%s));
"""

_INSERT_CLASS_SQL = """
INSERT INTO classes (
    repository_id,
    source_file_id,
    qualified_name,
    simple_name,
    kind,
    modifiers,
    super_class_name,
    start_line,
    end_line
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (source_file_id, qualified_name) DO UPDATE
SET simple_name = EXCLUDED.simple_name,
    kind = EXCLUDED.kind,
    modifiers = EXCLUDED.modifiers,
    super_class_name = EXCLUDED.super_class_name,
    start_line = EXCLUDED.start_line,
    end_line = EXCLUDED.end_line
RETURNING id;
"""

_INSERT_MEMBER_SQL = """
INSERT INTO class_members (
    repository_id,
    class_id,
    member_kind,
    name,
    signature,
    field_type,
    return_type,
    parameters,
    modifiers,
    start_line,
    end_line
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (class_id, member_kind, signature) DO UPDATE
SET name = EXCLUDED.name,
    field_type = EXCLUDED.field_type,
    return_type = EXCLUDED.return_type,
    parameters = EXCLUDED.parameters,
    modifiers = EXCLUDED.modifiers,
    start_line = EXCLUDED.start_line,
    end_line = EXCLUDED.end_line;
"""

_INSERT_DEPENDENCY_SQL = """
INSERT INTO class_dependencies (
    repository_id,
    source_class_id,
    target_class_id,
    target_qualified_name,
    dependency_kind
)
VALUES (%s, %s, NULL, %s, %s)
ON CONFLICT (source_class_id, target_qualified_name, dependency_kind) DO NOTHING;
"""


class JavaIndexPersistenceError(RuntimeError):
    """Raised when extracted Java structures cannot be persisted to PostgreSQL."""


@dataclass(frozen=True, slots=True)
class ExtractedJavaFile:
    """Bundle of extracted Java AST structures for a single source file."""

    relative_path: Path
    package_and_imports: PackageAndImportsResult
    type_declarations: TypeDeclarationsResult
    members: MembersResult
    dependencies: DependenciesResult
    source_content: str | None = None
    content_hash: str | None = None
    size_bytes: int | None = None


@dataclass(frozen=True, slots=True)
class PersistedJavaFileIds:
    """Database IDs assigned to a persisted source file and its classes."""

    relative_path: str
    source_file_id: uuid.UUID
    class_ids_by_nested_name: dict[str, uuid.UUID]


@dataclass(frozen=True, slots=True)
class JavaIndexPersistenceResult:
    """Summary counts of persisted Java index records for a repository revision."""

    repository_id: uuid.UUID
    revision: str
    source_files_persisted: int
    packages_persisted: int
    classes_persisted: int
    members_persisted: int
    dependencies_persisted: int
    persisted_files: tuple[PersistedJavaFileIds, ...] = ()


def _member_signature(member: MethodMember | ConstructorMember | FieldMember) -> str:
    if isinstance(member, FieldMember):
        return member.name
    params = ",".join(param.declared_type for param in member.parameters)
    return f"{member.name}({params})"


def _member_parameters_json(member: MethodMember | ConstructorMember | FieldMember) -> Jsonb:
    if isinstance(member, FieldMember):
        return Jsonb([])
    return Jsonb(
        [
            {
                "name": param.name,
                "type": param.declared_type,
                "varargs": param.is_varargs,
            }
            for param in member.parameters
        ]
    )


def _qualified_type_name(package_name: str | None, nested_name: str) -> str:
    return f"{package_name}.{nested_name}" if package_name else nested_name


def _superclass_lookup(dependencies: DependenciesResult) -> dict[str, str]:
    superclasses: dict[str, str] = {}
    for dep in dependencies.dependencies:
        if dep.dependency_type == DependencyType.EXTENDS:
            superclasses.setdefault(dep.source_type, dep.target_qualified_name or dep.target_type)
    return superclasses


def _upsert_package(
    cursor: Any,
    repository_id: uuid.UUID,
    package_name: str | None,
    package_cache: dict[str, uuid.UUID],
) -> uuid.UUID | None:
    if not package_name:
        return None
    cached = package_cache.get(package_name)
    if cached is not None:
        return cached
    cursor.execute(_UPSERT_PACKAGE_SQL, (repository_id, package_name))
    package_id = cursor.fetchone()[0]
    package_cache[package_name] = package_id
    return package_id


def _persist_single_file(
    cursor: Any,
    *,
    repository_id: uuid.UUID,
    revision: str,
    extracted: ExtractedJavaFile,
    package_cache: dict[str, uuid.UUID],
) -> tuple[PersistedJavaFileIds, int, int, int]:
    package_name = extracted.package_and_imports.package_name
    package_id = _upsert_package(cursor, repository_id, package_name, package_cache)

    resolved_content_hash = extracted.content_hash
    if resolved_content_hash is None and extracted.source_content is not None:
        resolved_content_hash = compute_content_hash(extracted.source_content)

    resolved_size_bytes = extracted.size_bytes
    if resolved_size_bytes is None and extracted.source_content is not None:
        resolved_size_bytes = len(extracted.source_content.encode("utf-8"))

    cursor.execute(
        _UPSERT_SOURCE_FILE_SQL,
        (
            repository_id,
            revision,
            extracted.relative_path.as_posix(),
            resolved_content_hash,
            resolved_size_bytes,
            package_id,
        ),
    )
    source_file_id = cursor.fetchone()[0]
    if extracted.source_content is not None:
        upsert_source_file_content(
            cursor,
            source_file_id=source_file_id,
            repository_id=repository_id,
            content=extracted.source_content,
            content_hash=resolved_content_hash,
        )
    cursor.execute(_DELETE_CLASSES_FOR_SOURCE_FILE_SQL, (source_file_id, repository_id))

    superclasses = _superclass_lookup(extracted.dependencies)
    class_ids_by_nested_name: dict[str, uuid.UUID] = {}

    for decl in extracted.type_declarations.declarations:
        qualified_name = _qualified_type_name(package_name, decl.nested_name)
        super_class_name = (
            superclasses.get(decl.nested_name) if decl.kind == "class" else None
        )
        cursor.execute(
            _INSERT_CLASS_SQL,
            (
                repository_id,
                source_file_id,
                qualified_name,
                decl.simple_name,
                decl.kind,
                list(decl.modifiers),
                super_class_name,
                decl.start_line,
                decl.end_line,
            ),
        )
        class_ids_by_nested_name[decl.nested_name] = cursor.fetchone()[0]

    members_persisted = 0
    for member in extracted.members.members:
        class_id = class_ids_by_nested_name.get(member.containing_type)
        if class_id is None:
            continue
        field_type = member.declared_type if isinstance(member, FieldMember) else None
        return_type = member.return_type if isinstance(member, MethodMember) else None
        cursor.execute(
            _INSERT_MEMBER_SQL,
            (
                repository_id,
                class_id,
                member.member_kind,
                member.name,
                _member_signature(member),
                field_type,
                return_type,
                _member_parameters_json(member),
                list(member.modifiers),
                member.start_line,
                member.end_line,
            ),
        )
        members_persisted += 1

    dependencies_persisted = 0
    seen_deps: set[tuple[uuid.UUID, str, str]] = set()
    for dep in extracted.dependencies.dependencies:
        source_class_id = class_ids_by_nested_name.get(dep.source_type)
        if source_class_id is None:
            continue
        db_kind = _DEPENDENCY_KIND_MAP[dep.dependency_type]
        target_name = dep.target_qualified_name or dep.target_type
        dedup_key = (source_class_id, target_name, db_kind)
        if dedup_key in seen_deps:
            continue
        seen_deps.add(dedup_key)
        cursor.execute(
            _INSERT_DEPENDENCY_SQL,
            (repository_id, source_class_id, target_name, db_kind),
        )
        dependencies_persisted += 1

    persisted_ids = PersistedJavaFileIds(
        relative_path=extracted.relative_path.as_posix(),
        source_file_id=source_file_id,
        class_ids_by_nested_name=class_ids_by_nested_name,
    )
    return persisted_ids, len(class_ids_by_nested_name), members_persisted, dependencies_persisted


def persist_extracted_java_index(
    connection: Connection[Any],
    *,
    repository_id: uuid.UUID,
    revision: str,
    files: Iterable[ExtractedJavaFile],
    prune_missing_files: bool = True,
) -> JavaIndexPersistenceResult:
    """Atomically persist extracted Java files, packages, classes, members, and dependencies."""
    normalized_revision = revision.strip()
    if not normalized_revision:
        raise ValueError("revision must not be blank.")

    file_list = list(files)
    package_cache: dict[str, uuid.UUID] = {}
    persisted_files: list[PersistedJavaFileIds] = []
    classes_persisted = 0
    members_persisted = 0
    dependencies_persisted = 0

    try:
        with connection.transaction():
            with connection.cursor() as cursor:
                if prune_missing_files:
                    cursor.execute(
                        _PRUNE_STALE_SOURCE_FILES_SQL,
                        (
                            repository_id,
                            normalized_revision,
                            [item.relative_path.as_posix() for item in file_list],
                        ),
                    )

                for extracted in file_list:
                    persisted_ids, cls_count, mem_count, dep_count = _persist_single_file(
                        cursor,
                        repository_id=repository_id,
                        revision=normalized_revision,
                        extracted=extracted,
                        package_cache=package_cache,
                    )
                    persisted_files.append(persisted_ids)
                    classes_persisted += cls_count
                    members_persisted += mem_count
                    dependencies_persisted += dep_count
    except psycopg.Error as exc:
        LOGGER.exception("Failed to persist Java index for repository %s.", repository_id)
        raise JavaIndexPersistenceError(
            f"Failed to persist Java index for repository {repository_id}: {exc}"
        ) from exc

    return JavaIndexPersistenceResult(
        repository_id=repository_id,
        revision=normalized_revision,
        source_files_persisted=len(file_list),
        packages_persisted=len(package_cache),
        classes_persisted=classes_persisted,
        members_persisted=members_persisted,
        dependencies_persisted=dependencies_persisted,
        persisted_files=tuple(persisted_files),
    )


class JavaIndexStore:
    """Persists extracted Java structures into PostgreSQL using the worker connection pool."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def persist_repository_index(
        self,
        *,
        repository_id: uuid.UUID,
        revision: str,
        files: Iterable[ExtractedJavaFile],
        prune_missing_files: bool = True,
    ) -> JavaIndexPersistenceResult:
        """Persist all extracted Java structures for a repository revision in one transaction."""
        try:
            with self._database.connection() as connection:
                return persist_extracted_java_index(
                    connection,
                    repository_id=repository_id,
                    revision=revision,
                    files=files,
                    prune_missing_files=prune_missing_files,
                )
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception("Database error persisting Java index for %s.", repository_id)
            raise JavaIndexPersistenceError(
                f"Database error persisting Java index for {repository_id}: {exc}"
            ) from exc
