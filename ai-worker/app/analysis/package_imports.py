from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.parser.locations import SourceLocation, extract_source_location
from app.parser.source_parser import ParsedJavaFile

if TYPE_CHECKING:
    from tree_sitter import Node
else:
    Node = Any


@dataclass(frozen=True, slots=True)
class ImportDeclaration:
    """Represents a single Java import declaration extracted from a Tree-sitter AST."""

    qualified_name: str
    target_name: str
    is_static: bool
    is_wildcard: bool
    location: SourceLocation | None = None


@dataclass(frozen=True, slots=True)
class PackageAndImportsResult:
    """Package declaration and deduplicated imports for a parsed Java source file."""

    relative_path: Path
    package_name: str | None
    imports: tuple[ImportDeclaration, ...]
    has_syntax_errors: bool
    package_location: SourceLocation | None = None

    @property
    def is_default_package(self) -> bool:
        """Return True when the file has no package declaration."""
        return self.package_name is None


def _node_text(node: Node) -> str | None:
    if node.is_missing or node.type == "ERROR":
        return None
    raw = node.text
    if raw is None:
        return None
    text = raw.decode("utf-8", errors="replace").strip()
    return text if text else None


def _extract_qualified_name(node: Node | None) -> str | None:
    if node is None or node.is_missing or node.type == "ERROR":
        return None

    if node.type == "identifier":
        return _node_text(node)

    if node.type == "scoped_identifier":
        scope_node = node.child_by_field_name("scope")
        name_node = node.child_by_field_name("name")
        if scope_node is not None and name_node is not None:
            scope = _extract_qualified_name(scope_node)
            name = _extract_qualified_name(name_node)
            if scope and name:
                return f"{scope}.{name}"
            return None

        parts: list[str] = []
        stack: list[Node] = [node]
        while stack:
            current = stack.pop()
            if current.is_missing or current.type == "ERROR":
                return None
            if current.type == "identifier":
                part = _node_text(current)
                if not part:
                    return None
                parts.append(part)
            elif current.type == "scoped_identifier":
                stack.extend(reversed(current.children))
        return ".".join(parts) if parts else None

    return None


def _extract_package_name(package_node: Node) -> str | None:
    name_node = package_node.child_by_field_name("name")
    if name_node is None:
        for child in package_node.children:
            if child.type in ("scoped_identifier", "identifier"):
                name_node = child
                break
    return _extract_qualified_name(name_node)


def _extract_import(import_node: Node, relative_path: Path) -> ImportDeclaration | None:
    is_static = False
    is_wildcard = False
    name_node: Node | None = import_node.child_by_field_name("name")

    for child in import_node.children:
        if child.type == "static":
            is_static = True
        elif child.type in ("asterisk", "*"):
            is_wildcard = True
        elif name_node is None and child.type in ("scoped_identifier", "identifier"):
            name_node = child

    target_name = _extract_qualified_name(name_node)
    if not target_name:
        return None

    qualified_name = f"{target_name}.*" if is_wildcard else target_name
    return ImportDeclaration(
        qualified_name=qualified_name,
        target_name=target_name,
        is_static=is_static,
        is_wildcard=is_wildcard,
        location=extract_source_location(import_node, relative_path),
    )


def _iter_header_nodes(root_node: Node) -> Iterable[Node]:
    """Yield top-level declaration nodes, including those recovered inside top-level ERRORs."""
    for child in root_node.children:
        if child.type in ("package_declaration", "import_declaration"):
            yield child
        elif child.type == "ERROR":
            for nested in child.children:
                if nested.type in ("package_declaration", "import_declaration"):
                    yield nested


def extract_package_and_imports(parsed_file: ParsedJavaFile) -> PackageAndImportsResult:
    """Extract package declaration and ordered, unique imports from a ParsedJavaFile."""
    package_name: str | None = None
    package_location: SourceLocation | None = None
    imports: list[ImportDeclaration] = []
    seen_imports: set[tuple[str, bool, bool]] = set()

    for node in _iter_header_nodes(parsed_file.root_node):
        if node.type == "package_declaration":
            if package_name is None:
                extracted_pkg = _extract_package_name(node)
                if extracted_pkg is not None:
                    package_name = extracted_pkg
                    package_location = extract_source_location(node, parsed_file.relative_path)
        elif node.type == "import_declaration":
            extracted = _extract_import(node, parsed_file.relative_path)
            if extracted is None:
                continue
            dedup_key = (extracted.qualified_name, extracted.is_static, extracted.is_wildcard)
            if dedup_key not in seen_imports:
                seen_imports.add(dedup_key)
                imports.append(extracted)

    return PackageAndImportsResult(
        relative_path=parsed_file.relative_path,
        package_name=package_name,
        imports=tuple(imports),
        has_syntax_errors=parsed_file.has_syntax_errors,
        package_location=package_location,
    )


class PackageImportExtractor:
    """Extracts package declarations and import lists from parsed Java ASTs."""

    def extract(self, parsed_file: ParsedJavaFile) -> PackageAndImportsResult:
        """Extract package and import declarations for a single ParsedJavaFile."""
        return extract_package_and_imports(parsed_file)

    def extract_many(
        self,
        parsed_files: Iterable[ParsedJavaFile],
    ) -> list[PackageAndImportsResult]:
        """Extract package and import declarations for multiple parsed Java files."""
        return [self.extract(parsed_file) for parsed_file in parsed_files]
