import logging
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.parser.java_parser import JavaParseError, JavaParser, get_java_parser
from app.parser.locations import SourceLocation, extract_source_location

if TYPE_CHECKING:
    from tree_sitter import Node, Tree
else:
    Node = Any
    Tree = Any

LOGGER = logging.getLogger(__name__)


class JavaFileReadError(RuntimeError):
    """Raised when a Java source file cannot be safely read or decoded."""

    def __init__(self, message: str, *, error_type: str) -> None:
        super().__init__(message)
        self.error_type = error_type


@dataclass(frozen=True, slots=True)
class SyntaxErrorInfo:
    """Location and kind of a Tree-sitter syntax error or missing token."""

    location: SourceLocation
    is_missing: bool
    node_type: str

    @property
    def start_line(self) -> int:
        """1-based start line of the syntax error."""
        return self.location.start_line

    @property
    def start_column(self) -> int:
        """1-based start column of the syntax error."""
        return self.location.start_column

    @property
    def end_line(self) -> int:
        """1-based end line of the syntax error."""
        return self.location.end_line

    @property
    def end_column(self) -> int:
        """1-based end column of the syntax error."""
        return self.location.end_column


@dataclass(frozen=True, slots=True)
class ParsedJavaFile:
    """Structured parse output for a single Java source file."""

    relative_path: Path
    tree: Tree
    root_node: Node
    has_syntax_errors: bool
    syntax_errors: tuple[SyntaxErrorInfo, ...]


@dataclass(frozen=True, slots=True)
class FileParseFailure:
    """Represents a file that could not be read, decoded, or parsed."""

    relative_path: Path
    error_type: str
    message: str


@dataclass(frozen=True, slots=True)
class BatchParseResult:
    """Aggregated results and per-file failures from parsing a set of Java files."""

    parsed_files: list[ParsedJavaFile]
    failed_files: list[FileParseFailure]

    @property
    def total_files(self) -> int:
        """Total number of files attempted."""
        return len(self.parsed_files) + len(self.failed_files)

    @property
    def syntax_error_file_count(self) -> int:
        """Number of parsed files that contain at least one syntax error."""
        return sum(1 for item in self.parsed_files if item.has_syntax_errors)


def _collect_syntax_errors(
    root_node: Node,
    relative_path: Path,
) -> tuple[SyntaxErrorInfo, ...]:
    if not root_node.has_error:
        return ()

    errors: list[SyntaxErrorInfo] = []
    stack: list[Node] = [root_node]
    while stack:
        node = stack.pop()
        if node.type == "ERROR" or node.is_missing:
            location = extract_source_location(node, relative_path)
            if location is not None:
                errors.append(
                    SyntaxErrorInfo(
                        location=location,
                        is_missing=bool(node.is_missing),
                        node_type=str(node.type),
                    )
                )
            continue

        if node.has_error:
            stack.extend(reversed(node.children))

    return tuple(errors)


def _resolve_safe_source_path(root_path: Path, relative_path: Path) -> Path:
    if relative_path.is_absolute():
        raise JavaFileReadError(
            f"Expected repository-relative path, got absolute path: {relative_path}",
            error_type="invalid_path",
        )

    candidate = root_path / relative_path
    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise JavaFileReadError(
            f"Failed to resolve path {relative_path}: {exc}",
            error_type="io_error",
        ) from exc

    if not resolved.is_relative_to(root_path):
        raise JavaFileReadError(
            f"Path escapes repository root: {relative_path}",
            error_type="invalid_path",
        )
    if candidate.is_symlink():
        raise JavaFileReadError(
            f"Refusing to read symlinked source file: {relative_path}",
            error_type="invalid_path",
        )
    return resolved


class JavaSourceParser:
    """Reads discovered Java source files and parses them using a reusable JavaParser."""

    def __init__(self, parser: JavaParser | None = None) -> None:
        self._parser = parser if parser is not None else get_java_parser()

    def parse_file(
        self,
        repository_root: Path | str,
        relative_path: Path | str,
    ) -> ParsedJavaFile:
        """Read and parse a single Java file, preserving syntax-error ASTs."""
        root_path = Path(repository_root).resolve()
        rel_path = Path(relative_path)
        file_path = _resolve_safe_source_path(root_path, rel_path)

        try:
            source_code = file_path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise JavaFileReadError(
                f"Failed to decode {rel_path.as_posix()} as UTF-8: {exc}",
                error_type="decode_error",
            ) from exc
        except OSError as exc:
            raise JavaFileReadError(
                f"Failed to read {rel_path.as_posix()}: {exc}",
                error_type="io_error",
            ) from exc

        tree = self._parser.parse(source_code)
        root_node = tree.root_node
        syntax_errors = _collect_syntax_errors(root_node, rel_path)

        return ParsedJavaFile(
            relative_path=rel_path,
            tree=tree,
            root_node=root_node,
            has_syntax_errors=bool(root_node.has_error or syntax_errors),
            syntax_errors=syntax_errors,
        )

    def parse_files(
        self,
        repository_root: Path | str,
        relative_paths: Iterable[Path | str],
    ) -> BatchParseResult:
        """Parse all given repository-relative Java paths without aborting on per-file errors."""
        root_path = Path(repository_root).resolve()
        parsed_files: list[ParsedJavaFile] = []
        failed_files: list[FileParseFailure] = []

        for raw_path in relative_paths:
            rel_path = Path(raw_path)
            try:
                parsed = self.parse_file(root_path, rel_path)
                parsed_files.append(parsed)
            except JavaFileReadError as exc:
                LOGGER.warning("Skipping unreadable Java file %s: %s", rel_path.as_posix(), exc)
                failed_files.append(
                    FileParseFailure(
                        relative_path=rel_path,
                        error_type=exc.error_type,
                        message=str(exc),
                    )
                )
            except JavaParseError as exc:
                LOGGER.warning("Failed to parse Java file %s: %s", rel_path.as_posix(), exc)
                failed_files.append(
                    FileParseFailure(
                        relative_path=rel_path,
                        error_type="parse_error",
                        message=str(exc),
                    )
                )

        return BatchParseResult(parsed_files=parsed_files, failed_files=failed_files)
