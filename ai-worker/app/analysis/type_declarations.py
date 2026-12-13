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

TYPE_DECLARATION_NODE_KINDS: dict[str, str] = {
    "class_declaration": "class",
    "interface_declaration": "interface",
    "enum_declaration": "enum",
    "record_declaration": "record",
}

_RECOGNIZED_MODIFIERS: frozenset[str] = frozenset(
    {
        "public",
        "protected",
        "private",
        "static",
        "abstract",
        "final",
        "sealed",
        "non-sealed",
        "strictfp",
    }
)

_SKIPPED_BODY_CONTAINERS: frozenset[str] = frozenset(
    {
        "method_declaration",
        "constructor_declaration",
        "compact_constructor_declaration",
        "static_initializer",
        "block",
        "lambda_expression",
    }
)


@dataclass(frozen=True, slots=True)
class TypeDeclaration:
    """Represents a Java class, interface, enum, or record extracted from an AST."""

    simple_name: str
    nested_name: str
    kind: str
    modifiers: tuple[str, ...]
    location: SourceLocation
    enclosing_type: str | None
    nesting_depth: int

    @property
    def is_nested(self) -> bool:
        """Return True when this type is declared inside another type."""
        return self.enclosing_type is not None

    @property
    def start_line(self) -> int:
        """1-based start line of the type declaration."""
        return self.location.start_line

    @property
    def start_column(self) -> int:
        """1-based start column of the type declaration."""
        return self.location.start_column

    @property
    def end_line(self) -> int:
        """1-based end line of the type declaration."""
        return self.location.end_line

    @property
    def end_column(self) -> int:
        """1-based end column of the type declaration."""
        return self.location.end_column


@dataclass(frozen=True, slots=True)
class TypeDeclarationsResult:
    """Extracted type declarations for a single parsed Java source file."""

    relative_path: Path
    declarations: tuple[TypeDeclaration, ...]
    has_syntax_errors: bool


def _node_text(node: Node | None) -> str | None:
    if node is None or node.is_missing or node.type == "ERROR":
        return None
    raw = node.text
    if raw is None:
        return None
    text = raw.decode("utf-8", errors="replace").strip()
    return text if text else None


def _extract_type_name(node: Node) -> str | None:
    name_node = node.child_by_field_name("name")
    if name_node is None:
        for child in node.children:
            if child.type == "identifier":
                name_node = child
                break
    return _node_text(name_node)


def _extract_modifiers(node: Node) -> tuple[str, ...]:
    modifiers: list[str] = []
    for child in node.children:
        if child.type != "modifiers":
            continue
        for mod_child in child.children:
            if mod_child.type in ("annotation", "marker_annotation") or mod_child.is_missing:
                continue
            token = mod_child.type if mod_child.type in _RECOGNIZED_MODIFIERS else _node_text(mod_child)
            if token in _RECOGNIZED_MODIFIERS and token not in modifiers:
                modifiers.append(token)
    return tuple(modifiers)


def extract_type_declarations(parsed_file: ParsedJavaFile) -> TypeDeclarationsResult:
    """Extract ordered class, interface, enum, and record declarations from a ParsedJavaFile."""
    declarations: list[TypeDeclaration] = []
    stack: list[tuple[Node, tuple[str, ...]]] = [(parsed_file.root_node, ())]

    while stack:
        node, enclosing_names = stack.pop()
        node_type = node.type

        if node_type in _SKIPPED_BODY_CONTAINERS:
            continue

        kind = TYPE_DECLARATION_NODE_KINDS.get(node_type)
        if kind is not None:
            simple_name = _extract_type_name(node)
            location = extract_source_location(node, parsed_file.relative_path)
            if simple_name is not None and location is not None:
                enclosing_type = ".".join(enclosing_names) if enclosing_names else None
                next_enclosing = (*enclosing_names, simple_name)

                declarations.append(
                    TypeDeclaration(
                        simple_name=simple_name,
                        nested_name=".".join(next_enclosing),
                        kind=kind,
                        modifiers=_extract_modifiers(node),
                        location=location,
                        enclosing_type=enclosing_type,
                        nesting_depth=len(enclosing_names),
                    )
                )

                body_node = node.child_by_field_name("body")
                if body_node is not None:
                    stack.append((body_node, next_enclosing))
                else:
                    for child in reversed(node.children):
                        stack.append((child, next_enclosing))
            continue

        for child in reversed(node.children):
            stack.append((child, enclosing_names))

    return TypeDeclarationsResult(
        relative_path=parsed_file.relative_path,
        declarations=tuple(declarations),
        has_syntax_errors=parsed_file.has_syntax_errors,
    )


class TypeDeclarationExtractor:
    """Extracts class, interface, enum, and record declarations from parsed Java ASTs."""

    def extract(self, parsed_file: ParsedJavaFile) -> TypeDeclarationsResult:
        """Extract type declarations for a single ParsedJavaFile."""
        return extract_type_declarations(parsed_file)

    def extract_many(
        self,
        parsed_files: Iterable[ParsedJavaFile],
    ) -> list[TypeDeclarationsResult]:
        """Extract type declarations for multiple parsed Java files."""
        return [self.extract(parsed_file) for parsed_file in parsed_files]
