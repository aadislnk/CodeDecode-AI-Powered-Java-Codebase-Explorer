import os
from dataclasses import dataclass
from pathlib import Path

from app.config import settings

IGNORED_METADATA_DIRECTORIES: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".github",
        ".gitlab",
        ".idea",
        ".vscode",
        ".eclipse",
        ".settings",
    }
)

EXCLUDED_BUILD_AND_DEPENDENCY_DIRECTORIES: frozenset[str] = frozenset(
    {
        "target",
        "build",
        "out",
        "dist",
        ".gradle",
        ".mvn",
        "node_modules",
        "vendor",
        ".venv",
        "venv",
        "__pycache__",
        "generated-sources",
        "generated-test-sources",
        "apt_generated",
        "apt_generated_test",
    }
)

EXCLUDED_DIRECTORIES: frozenset[str] = (
    IGNORED_METADATA_DIRECTORIES | EXCLUDED_BUILD_AND_DEPENDENCY_DIRECTORIES
)

EXCLUDED_GENERATED_FILE_SUFFIXES: tuple[str, ...] = ("_.java",)


class JavaDiscoveryError(RuntimeError):
    """Raised when Java file discovery cannot inspect the given repository root."""


@dataclass(frozen=True, slots=True)
class DiscoveryStats:
    """Counts collected during Java source file discovery without reading contents."""

    discovered_count: int
    excluded_directory_count: int
    excluded_file_count: int
    oversized_file_count: int
    limit_skipped_count: int


@dataclass(frozen=True, slots=True)
class JavaDiscoveryResult:
    """Discovered repository-relative Java file paths and discovery statistics."""

    files: list[Path]
    stats: DiscoveryStats


def discover_java_files_with_stats(
    repository_root: Path | str,
    *,
    max_file_size_bytes: int = settings.MAX_JAVA_FILE_SIZE_BYTES,
    max_files: int = settings.MAX_FILES_PER_REPOSITORY,
    excluded_directories: frozenset[str] = EXCLUDED_DIRECTORIES,
    excluded_file_suffixes: tuple[str, ...] = EXCLUDED_GENERATED_FILE_SUFFIXES,
) -> JavaDiscoveryResult:
    """Recursively discover filtered .java files under repository_root with statistics."""
    if max_file_size_bytes <= 0:
        raise ValueError("max_file_size_bytes must be greater than zero.")
    if max_files <= 0:
        raise ValueError("max_files must be greater than zero.")

    root_path = Path(repository_root).resolve()
    if not root_path.exists():
        raise JavaDiscoveryError(f"Repository root does not exist: {root_path}")
    if not root_path.is_dir():
        raise JavaDiscoveryError(f"Repository root is not a directory: {root_path}")

    eligible_files: list[Path] = []
    excluded_directory_count = 0
    excluded_file_count = 0
    oversized_file_count = 0

    for dirpath, dirnames, filenames in os.walk(root_path, topdown=True, followlinks=False):
        current_dir = Path(dirpath)
        kept_dirnames: list[str] = []
        for name in sorted(dirnames):
            if name in excluded_directories or (current_dir / name).is_symlink():
                excluded_directory_count += 1
                continue
            kept_dirnames.append(name)
        dirnames[:] = kept_dirnames

        for filename in sorted(filenames):
            if not filename.endswith(".java"):
                continue
            file_path = current_dir / filename
            if file_path.is_symlink():
                excluded_file_count += 1
                continue
            if excluded_file_suffixes and filename.endswith(excluded_file_suffixes):
                excluded_file_count += 1
                continue
            if file_path.stat().st_size > max_file_size_bytes:
                oversized_file_count += 1
                continue
            eligible_files.append(file_path.relative_to(root_path))

    eligible_files.sort(key=lambda path: path.as_posix())
    kept_files = eligible_files[:max_files]
    limit_skipped_count = max(0, len(eligible_files) - len(kept_files))

    stats = DiscoveryStats(
        discovered_count=len(kept_files),
        excluded_directory_count=excluded_directory_count,
        excluded_file_count=excluded_file_count,
        oversized_file_count=oversized_file_count,
        limit_skipped_count=limit_skipped_count,
    )
    return JavaDiscoveryResult(files=kept_files, stats=stats)


def discover_java_files(
    repository_root: Path | str,
    *,
    max_file_size_bytes: int = settings.MAX_JAVA_FILE_SIZE_BYTES,
    max_files: int = settings.MAX_FILES_PER_REPOSITORY,
    excluded_directories: frozenset[str] = EXCLUDED_DIRECTORIES,
    excluded_file_suffixes: tuple[str, ...] = EXCLUDED_GENERATED_FILE_SUFFIXES,
) -> list[Path]:
    """Recursively discover filtered .java files under repository_root as sorted relative Paths."""
    return discover_java_files_with_stats(
        repository_root,
        max_file_size_bytes=max_file_size_bytes,
        max_files=max_files,
        excluded_directories=excluded_directories,
        excluded_file_suffixes=excluded_file_suffixes,
    ).files


class JavaFileDiscoverer:
    """Service that discovers filtered Java source files inside a cloned repository."""

    def __init__(
        self,
        *,
        max_file_size_bytes: int = settings.MAX_JAVA_FILE_SIZE_BYTES,
        max_files: int = settings.MAX_FILES_PER_REPOSITORY,
        excluded_directories: frozenset[str] = EXCLUDED_DIRECTORIES,
        excluded_file_suffixes: tuple[str, ...] = EXCLUDED_GENERATED_FILE_SUFFIXES,
    ) -> None:
        if max_file_size_bytes <= 0:
            raise ValueError("max_file_size_bytes must be greater than zero.")
        if max_files <= 0:
            raise ValueError("max_files must be greater than zero.")

        self._max_file_size_bytes = max_file_size_bytes
        self._max_files = max_files
        self._excluded_directories = excluded_directories
        self._excluded_file_suffixes = excluded_file_suffixes

    def discover_with_stats(self, repository_root: Path | str) -> JavaDiscoveryResult:
        """Return filtered relative .java paths and discovery statistics."""
        return discover_java_files_with_stats(
            repository_root,
            max_file_size_bytes=self._max_file_size_bytes,
            max_files=self._max_files,
            excluded_directories=self._excluded_directories,
            excluded_file_suffixes=self._excluded_file_suffixes,
        )

    def discover(self, repository_root: Path | str) -> list[Path]:
        """Return deterministic relative paths for filtered .java files under repository_root."""
        return self.discover_with_stats(repository_root).files
