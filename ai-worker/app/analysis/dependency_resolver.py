import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from app.analysis.package_imports import PackageAndImportsResult


class ResolutionStatus(StrEnum):
    """Outcome of attempting to resolve a class dependency target."""

    RESOLVED = "resolved"
    UNRESOLVED = "unresolved"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class IndexedClassEntry:
    """Minimal indexed class record used for in-repository dependency resolution."""

    class_id: uuid.UUID
    source_file_id: uuid.UUID
    source_file_path: str
    package_name: str | None
    qualified_name: str
    simple_name: str


@dataclass(frozen=True, slots=True)
class DependencyRecordToResolve:
    """Minimal persisted dependency record awaiting target_class_id resolution."""

    dependency_id: uuid.UUID
    source_class_id: uuid.UUID
    target_qualified_name: str
    current_target_class_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class DependencyResolutionMatch:
    """Resolution decision for a single class_dependencies row."""

    dependency_id: uuid.UUID
    status: ResolutionStatus
    target_class_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class DependencyResolutionSummary:
    """Summary counts returned after resolving repository class dependencies."""

    repository_id: uuid.UUID
    total_dependencies: int
    resolved_count: int
    unresolved_count: int
    ambiguous_count: int
    updated_count: int


class RepositoryClassIndex:
    """In-memory lookup index of classes belonging to a single repository."""

    def __init__(self, classes: Iterable[IndexedClassEntry]) -> None:
        self.by_id: dict[uuid.UUID, IndexedClassEntry] = {}
        self.by_qualified_name: dict[str, list[IndexedClassEntry]] = defaultdict(list)
        self.by_simple_name: dict[str, list[IndexedClassEntry]] = defaultdict(list)
        self.by_source_file_id: dict[uuid.UUID, list[IndexedClassEntry]] = defaultdict(list)

        for entry in classes:
            self.by_id[entry.class_id] = entry
            self.by_qualified_name[entry.qualified_name].append(entry)
            self.by_simple_name[entry.simple_name].append(entry)
            self.by_source_file_id[entry.source_file_id].append(entry)


def _match_unique(candidates: list[IndexedClassEntry]) -> tuple[ResolutionStatus, uuid.UUID | None]:
    if not candidates:
        return ResolutionStatus.UNRESOLVED, None
    unique_ids = {candidate.class_id for candidate in candidates}
    if len(unique_ids) == 1:
        return ResolutionStatus.RESOLVED, next(iter(unique_ids))
    return ResolutionStatus.AMBIGUOUS, None


def _exact_import_lookup(
    package_and_imports: PackageAndImportsResult | None,
    target_name: str,
) -> str | None:
    if package_and_imports is None:
        return None
    exact_map: dict[str, str] = {}
    for imp in package_and_imports.imports:
        if imp.is_static or imp.is_wildcard:
            continue
        simple = imp.target_name.rsplit(".", 1)[-1]
        exact_map.setdefault(simple, imp.target_name)

    if "." in target_name:
        head, tail = target_name.split(".", 1)
        if head in exact_map:
            return f"{exact_map[head]}.{tail}"
        return None
    return exact_map.get(target_name)


def _wildcard_import_candidates(
    package_and_imports: PackageAndImportsResult | None,
    target_name: str,
    index: RepositoryClassIndex,
) -> list[IndexedClassEntry]:
    if package_and_imports is None:
        return []
    matches: list[IndexedClassEntry] = []
    for imp in package_and_imports.imports:
        if imp.is_static or not imp.is_wildcard:
            continue
        candidate_qname = f"{imp.target_name}.{target_name}"
        matches.extend(index.by_qualified_name.get(candidate_qname, ()))
    return matches


def _enclosing_hierarchy_candidates(
    source_class: IndexedClassEntry,
    target_name: str,
    index: RepositoryClassIndex,
) -> list[IndexedClassEntry]:
    """Check enclosing outer-type scopes (e.g., com.example.Outer.Inner)."""
    prefix = source_class.qualified_name
    while True:
        candidate = f"{prefix}.{target_name}"
        found = index.by_qualified_name.get(candidate)
        if found:
            return found
        if "." not in prefix:
            break
        prefix = prefix.rsplit(".", 1)[0]
        if source_class.package_name and prefix == source_class.package_name:
            break
    return []


def resolve_dependency_target(
    source_class: IndexedClassEntry,
    target_name: str,
    index: RepositoryClassIndex,
    *,
    package_and_imports: PackageAndImportsResult | None = None,
) -> tuple[ResolutionStatus, uuid.UUID | None]:
    """Resolve a target type reference against indexed classes in the same repository."""
    normalized = target_name.strip()
    if not normalized:
        return ResolutionStatus.UNRESOLVED, None

    # 1. Exact qualified name match
    exact_matches = index.by_qualified_name.get(normalized, [])
    if exact_matches:
        return _match_unique(exact_matches)

    # 2. Exact import match (if import metadata is supplied)
    imported_qname = _exact_import_lookup(package_and_imports, normalized)
    if imported_qname:
        imported_matches = index.by_qualified_name.get(imported_qname, [])
        if imported_matches:
            return _match_unique(imported_matches)

    # 3. Enclosing / nested class hierarchy in the same outer type
    nested_matches = _enclosing_hierarchy_candidates(source_class, normalized, index)
    if nested_matches:
        return _match_unique(nested_matches)

    # 4. Same-file nested/top-level class match by suffix or simple name
    if "." not in normalized:
        same_file_matches = [
            entry
            for entry in index.by_source_file_id.get(source_class.source_file_id, ())
            if entry.simple_name == normalized
        ]
        if same_file_matches:
            return _match_unique(same_file_matches)

    # 5. Same-package class (including nested like Outer.Inner)
    if source_class.package_name:
        same_pkg_qname = f"{source_class.package_name}.{normalized}"
        same_pkg_matches = index.by_qualified_name.get(same_pkg_qname, [])
        if same_pkg_matches:
            return _match_unique(same_pkg_matches)

    # 6. Wildcard imports (if import metadata is supplied)
    wildcard_matches = _wildcard_import_candidates(package_and_imports, normalized, index)
    if wildcard_matches:
        return _match_unique(wildcard_matches)

    # 7. Unambiguous simple class name fallback across the repository
    if "." not in normalized:
        simple_matches = index.by_simple_name.get(normalized, [])
        if simple_matches:
            return _match_unique(simple_matches)

    return ResolutionStatus.UNRESOLVED, None


def resolve_repository_dependency_batch(
    classes: Iterable[IndexedClassEntry],
    dependencies: Iterable[DependencyRecordToResolve],
    *,
    imports_by_file_path: Mapping[str, PackageAndImportsResult] | None = None,
) -> list[DependencyResolutionMatch]:
    """Compute resolution outcomes for a batch of repository class dependencies."""
    index = RepositoryClassIndex(classes)
    results: list[DependencyResolutionMatch] = []

    for dep in dependencies:
        source_class = index.by_id.get(dep.source_class_id)
        if source_class is None:
            results.append(
                DependencyResolutionMatch(
                    dependency_id=dep.dependency_id,
                    status=ResolutionStatus.UNRESOLVED,
                    target_class_id=None,
                )
            )
            continue

        pkg_imports = (
            imports_by_file_path.get(source_class.source_file_path)
            if imports_by_file_path is not None
            else None
        )
        status, target_class_id = resolve_dependency_target(
            source_class,
            dep.target_qualified_name,
            index,
            package_and_imports=pkg_imports,
        )
        results.append(
            DependencyResolutionMatch(
                dependency_id=dep.dependency_id,
                status=status,
                target_class_id=target_class_id,
            )
        )

    return results
