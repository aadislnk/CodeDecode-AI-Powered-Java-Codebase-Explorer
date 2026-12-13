import hashlib
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.analysis.dependencies import DependencyExtractor
from app.analysis.members import MemberExtractor
from app.analysis.package_imports import PackageImportExtractor
from app.analysis.type_declarations import TypeDeclarationExtractor
from app.database.java_index import ExtractedJavaFile
from app.parser.errors import AnalysisErrorCategory, JavaAnalysisIssue
from app.parser.locations import extract_source_location
from app.parser.source_parser import BatchParseResult, JavaSourceParser, ParsedJavaFile

if TYPE_CHECKING:
    from tree_sitter import Node
else:
    Node = Any

LOGGER = logging.getLogger(__name__)

_UNSUPPORTED_TOP_LEVEL_CONSTRUCTS: dict[str, str] = {
    "annotation_type_declaration": "Java annotation (@interface) declarations are not yet extracted.",
    "module_declaration": "Java module-info declarations are not yet extracted.",
}

_KNOWN_TOP_LEVEL_NODES: frozenset[str] = frozenset(
    {
        "package_declaration",
        "import_declaration",
        "class_declaration",
        "interface_declaration",
        "enum_declaration",
        "record_declaration",
        "line_comment",
        "block_comment",
        "ERROR",
        ";",
    }
)


@dataclass(frozen=True, slots=True)
class RepositoryAnalysisResult:
    """Aggregated extraction outputs, per-file issues, and failure tracking."""

    extracted_files: tuple[ExtractedJavaFile, ...]
    issues: tuple[JavaAnalysisIssue, ...]
    failed_files: tuple[Path, ...]
    partial_files: tuple[Path, ...]

    @property
    def total_files(self) -> int:
        """Total number of files processed (extracted + failed)."""
        return len(self.extracted_files) + len(self.failed_files)

    @property
    def has_errors(self) -> bool:
        """Return True when any file failed or produced analysis issues."""
        return bool(self.failed_files or self.issues)


def detect_unsupported_syntax(parsed_file: ParsedJavaFile) -> tuple[JavaAnalysisIssue, ...]:
    """Identify unsupported top-level Java constructs without failing extraction."""
    issues: list[JavaAnalysisIssue] = []
    for child in parsed_file.root_node.children:
        node_type = str(child.type)
        if node_type in _UNSUPPORTED_TOP_LEVEL_CONSTRUCTS:
            issues.append(
                JavaAnalysisIssue(
                    relative_path=parsed_file.relative_path,
                    category=AnalysisErrorCategory.UNSUPPORTED_SYNTAX,
                    message=_UNSUPPORTED_TOP_LEVEL_CONSTRUCTS[node_type],
                    location=extract_source_location(child, parsed_file.relative_path),
                    partially_parsed=True,
                )
            )
        elif node_type not in _KNOWN_TOP_LEVEL_NODES and not child.is_missing:
            issues.append(
                JavaAnalysisIssue(
                    relative_path=parsed_file.relative_path,
                    category=AnalysisErrorCategory.UNSUPPORTED_SYNTAX,
                    message=f"Unsupported top-level Java AST construct '{node_type}'.",
                    location=extract_source_location(child, parsed_file.relative_path),
                    partially_parsed=True,
                )
            )
    return tuple(issues)


def _syntax_issues_for_file(parsed_file: ParsedJavaFile) -> tuple[JavaAnalysisIssue, ...]:
    issues: list[JavaAnalysisIssue] = []
    for err in parsed_file.syntax_errors:
        kind = "Missing token" if err.is_missing else "Syntax error"
        issues.append(
            JavaAnalysisIssue(
                relative_path=parsed_file.relative_path,
                category=AnalysisErrorCategory.SYNTAX_ERROR,
                message=f"{kind} ({err.node_type}) at line {err.start_line}, column {err.start_column}.",
                location=err.location,
                partially_parsed=True,
            )
        )
    return tuple(issues)


class JavaAnalysisPipeline:
    """Coordinates source parsing and AST extraction with per-file error isolation."""

    def __init__(
        self,
        *,
        source_parser: JavaSourceParser | None = None,
        package_import_extractor: PackageImportExtractor | None = None,
        type_extractor: TypeDeclarationExtractor | None = None,
        member_extractor: MemberExtractor | None = None,
        dependency_extractor: DependencyExtractor | None = None,
    ) -> None:
        self._source_parser = source_parser if source_parser is not None else JavaSourceParser()
        self._package_import_extractor = (
            package_import_extractor
            if package_import_extractor is not None
            else PackageImportExtractor()
        )
        self._type_extractor = (
            type_extractor if type_extractor is not None else TypeDeclarationExtractor()
        )
        self._member_extractor = (
            member_extractor if member_extractor is not None else MemberExtractor()
        )
        self._dependency_extractor = (
            dependency_extractor if dependency_extractor is not None else DependencyExtractor()
        )

    def analyze_files(
        self,
        repository_root: Path | str,
        relative_paths: Iterable[Path | str],
    ) -> RepositoryAnalysisResult:
        """Parse and extract Java structures per file, isolating errors and partial ASTs."""
        root_path = Path(repository_root).resolve()
        batch: BatchParseResult = self._source_parser.parse_files(root_path, relative_paths)

        extracted_files: list[ExtractedJavaFile] = []
        issues: list[JavaAnalysisIssue] = []
        failed_files: list[Path] = []
        partial_files: list[Path] = []

        for failure in batch.failed_files:
            category = (
                AnalysisErrorCategory.SYNTAX_ERROR
                if failure.error_type == "parse_error"
                else AnalysisErrorCategory.FILE_READ_ERROR
            )
            issues.append(
                JavaAnalysisIssue(
                    relative_path=failure.relative_path,
                    category=category,
                    message=failure.message,
                    location=None,
                    partially_parsed=False,
                )
            )
            failed_files.append(failure.relative_path)

        for parsed_file in batch.parsed_files:
            file_issues = [
                *_syntax_issues_for_file(parsed_file),
                *detect_unsupported_syntax(parsed_file),
            ]
            try:
                package_and_imports = self._package_import_extractor.extract(parsed_file)
                type_declarations = self._type_extractor.extract(parsed_file)
                members = self._member_extractor.extract(parsed_file)
                dependencies = self._dependency_extractor.extract(
                    parsed_file,
                    package_and_imports=package_and_imports,
                )
            except Exception as exc:
                LOGGER.exception(
                    "AST extraction failed for %s.",
                    parsed_file.relative_path.as_posix(),
                )
                issues.extend(file_issues)
                issues.append(
                    JavaAnalysisIssue(
                        relative_path=parsed_file.relative_path,
                        category=AnalysisErrorCategory.EXTRACTION_ERROR,
                        message=f"AST extraction failed: {exc}",
                        location=None,
                        partially_parsed=False,
                    )
                )
                failed_files.append(parsed_file.relative_path)
                continue

            source_content: str | None = None
            content_hash: str | None = None
            size_bytes: int | None = None
            try:
                raw_bytes = (root_path / parsed_file.relative_path).read_bytes()
                decoded = raw_bytes.decode("utf-8")
                if "\x00" in decoded:
                    raise ValueError("Source file contains NUL byte.")
                source_content = decoded
                content_hash = hashlib.sha256(raw_bytes).hexdigest()
                size_bytes = len(raw_bytes)
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                LOGGER.warning(
                    "Failed to retain original UTF-8 content for %s: %s",
                    parsed_file.relative_path.as_posix(),
                    exc,
                )

            extracted_files.append(
                ExtractedJavaFile(
                    relative_path=parsed_file.relative_path,
                    package_and_imports=package_and_imports,
                    type_declarations=type_declarations,
                    members=members,
                    dependencies=dependencies,
                    source_content=source_content,
                    content_hash=content_hash,
                    size_bytes=size_bytes,
                )
            )
            issues.extend(file_issues)
            if parsed_file.has_syntax_errors or any(
                issue.category == AnalysisErrorCategory.UNSUPPORTED_SYNTAX for issue in file_issues
            ):
                partial_files.append(parsed_file.relative_path)

        return RepositoryAnalysisResult(
            extracted_files=tuple(extracted_files),
            issues=tuple(issues),
            failed_files=tuple(failed_files),
            partial_files=tuple(partial_files),
        )
