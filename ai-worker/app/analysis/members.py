from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.analysis.type_declarations import TYPE_DECLARATION_NODE_KINDS
from app.parser.locations import SourceLocation, extract_source_location
from app.parser.source_parser import ParsedJavaFile

if TYPE_CHECKING:
    from tree_sitter import Node
else:
    Node = Any

_RECOGNIZED_MEMBER_MODIFIERS: frozenset[str] = frozenset(
    {
        "public",
        "protected",
        "private",
        "static",
        "abstract",
        "final",
        "synchronized",
        "native",
        "strictfp",
        "default",
        "transient",
        "volatile",
    }
)

_SKIPPED_BLOCKS: frozenset[str] = frozenset(
    {
        "block",
        "constructor_body",
        "static_initializer",
        "lambda_expression",
    }
)


@dataclass(frozen=True, slots=True)
class ParameterInfo:
    """Represents a method or constructor parameter extracted from an AST."""

    name: str
    declared_type: str
    is_varargs: bool = False


@dataclass(frozen=True, slots=True)
class MethodMember:
    """Represents a Java method declaration."""

    name: str
    return_type: str
    parameters: tuple[ParameterInfo, ...]
    modifiers: tuple[str, ...]
    containing_type: str
    location: SourceLocation
    member_kind: str = "method"

    @property
    def start_line(self) -> int:
        """1-based start line of the method declaration."""
        return self.location.start_line

    @property
    def start_column(self) -> int:
        """1-based start column of the method declaration."""
        return self.location.start_column

    @property
    def end_line(self) -> int:
        """1-based end line of the method declaration."""
        return self.location.end_line

    @property
    def end_column(self) -> int:
        """1-based end column of the method declaration."""
        return self.location.end_column


@dataclass(frozen=True, slots=True)
class ConstructorMember:
    """Represents a Java constructor or compact record constructor declaration."""

    name: str
    parameters: tuple[ParameterInfo, ...]
    modifiers: tuple[str, ...]
    containing_type: str
    location: SourceLocation
    is_compact: bool = False
    member_kind: str = "constructor"

    @property
    def start_line(self) -> int:
        """1-based start line of the constructor declaration."""
        return self.location.start_line

    @property
    def start_column(self) -> int:
        """1-based start column of the constructor declaration."""
        return self.location.start_column

    @property
    def end_line(self) -> int:
        """1-based end line of the constructor declaration."""
        return self.location.end_line

    @property
    def end_column(self) -> int:
        """1-based end column of the constructor declaration."""
        return self.location.end_column


@dataclass(frozen=True, slots=True)
class FieldMember:
    """Represents a single Java field variable declared in a field_declaration."""

    name: str
    declared_type: str
    modifiers: tuple[str, ...]
    containing_type: str
    location: SourceLocation
    member_kind: str = "field"

    @property
    def start_line(self) -> int:
        """1-based start line of the field declaration."""
        return self.location.start_line

    @property
    def start_column(self) -> int:
        """1-based start column of the field declaration."""
        return self.location.start_column

    @property
    def end_line(self) -> int:
        """1-based end line of the field declaration."""
        return self.location.end_line

    @property
    def end_column(self) -> int:
        """1-based end column of the field declaration."""
        return self.location.end_column


TypeMember = MethodMember | ConstructorMember | FieldMember


@dataclass(frozen=True, slots=True)
class MembersResult:
    """Extracted methods, constructors, and fields for a single parsed Java source file."""

    relative_path: Path
    members: tuple[TypeMember, ...]
    has_syntax_errors: bool

    @property
    def methods(self) -> tuple[MethodMember, ...]:
        """Return extracted method declarations in source order."""
        return tuple(member for member in self.members if isinstance(member, MethodMember))

    @property
    def constructors(self) -> tuple[ConstructorMember, ...]:
        """Return extracted constructor declarations in source order."""
        return tuple(member for member in self.members if isinstance(member, ConstructorMember))

    @property
    def fields(self) -> tuple[FieldMember, ...]:
        """Return extracted field declarations in source order."""
        return tuple(member for member in self.members if isinstance(member, FieldMember))


def _node_text(node: Node | None) -> str | None:
    if node is None or node.is_missing or node.type == "ERROR":
        return None
    raw = node.text
    if raw is None:
        return None
    normalized = " ".join(raw.decode("utf-8", errors="replace").split())
    return normalized if normalized else None


def _extract_identifier_name(node: Node) -> str | None:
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
            token = (
                mod_child.type
                if mod_child.type in _RECOGNIZED_MEMBER_MODIFIERS
                else _node_text(mod_child)
            )
            if token in _RECOGNIZED_MEMBER_MODIFIERS and token not in modifiers:
                modifiers.append(token)
    return tuple(modifiers)


def _extract_type_text(type_node: Node | None, dimensions_node: Node | None = None) -> str | None:
    base = _node_text(type_node)
    if base is None:
        return None
    dims = _node_text(dimensions_node)
    if dims:
        return f"{base}{dims.replace(' ', '')}"
    return base


def _extract_parameters(declaration_node: Node) -> tuple[ParameterInfo, ...]:
    params_node = declaration_node.child_by_field_name("parameters")
    if params_node is None:
        for child in declaration_node.children:
            if child.type == "formal_parameters":
                params_node = child
                break
    if params_node is None:
        return ()

    parameters: list[ParameterInfo] = []
    for child in params_node.children:
        if child.type == "formal_parameter":
            param_type = _extract_type_text(
                child.child_by_field_name("type"),
                child.child_by_field_name("dimensions"),
            )
            param_name = _extract_identifier_name(child)
            if param_type and param_name:
                parameters.append(
                    ParameterInfo(name=param_name, declared_type=param_type, is_varargs=False)
                )
        elif child.type == "spread_parameter":
            param = _extract_spread_parameter(child)
            if param is not None:
                parameters.append(param)
    return tuple(parameters)


def _extract_spread_parameter(spread_node: Node) -> ParameterInfo | None:
    type_node: Node | None = None
    declarator_node: Node | None = None
    for child in spread_node.children:
        if child.type == "variable_declarator":
            declarator_node = child
        elif child.type not in ("modifiers", "...", "ERROR") and not child.is_missing:
            if type_node is None:
                type_node = child

    if declarator_node is None:
        return None
    param_name = _extract_identifier_name(declarator_node)
    base_type = _extract_type_text(
        type_node,
        declarator_node.child_by_field_name("dimensions"),
    )
    if not param_name or not base_type:
        return None
    return ParameterInfo(name=param_name, declared_type=f"{base_type}...", is_varargs=True)


def _extract_method(node: Node, containing_type: str, relative_path: Path) -> MethodMember | None:
    name = _extract_identifier_name(node)
    return_type = _extract_type_text(
        node.child_by_field_name("type"),
        node.child_by_field_name("dimensions"),
    )
    location = extract_source_location(node, relative_path)
    if not name or not return_type or location is None:
        return None

    return MethodMember(
        name=name,
        return_type=return_type,
        parameters=_extract_parameters(node),
        modifiers=_extract_modifiers(node),
        containing_type=containing_type,
        location=location,
    )


def _extract_constructor(
    node: Node,
    containing_type: str,
    relative_path: Path,
    *,
    is_compact: bool,
) -> ConstructorMember | None:
    name = _extract_identifier_name(node)
    location = extract_source_location(node, relative_path)
    if not name or location is None:
        return None

    return ConstructorMember(
        name=name,
        parameters=() if is_compact else _extract_parameters(node),
        modifiers=_extract_modifiers(node),
        containing_type=containing_type,
        location=location,
        is_compact=is_compact,
    )


def _extract_fields(
    node: Node,
    containing_type: str,
    relative_path: Path,
) -> list[FieldMember]:
    base_type_node = node.child_by_field_name("type")
    location = extract_source_location(node, relative_path)
    if _node_text(base_type_node) is None or location is None:
        return []

    modifiers = _extract_modifiers(node)

    fields: list[FieldMember] = []
    for child in node.children:
        if child.type != "variable_declarator":
            continue
        field_name = _extract_identifier_name(child)
        declared_type = _extract_type_text(
            base_type_node,
            child.child_by_field_name("dimensions"),
        )
        if not field_name or not declared_type:
            continue
        fields.append(
            FieldMember(
                name=field_name,
                declared_type=declared_type,
                modifiers=modifiers,
                containing_type=containing_type,
                location=location,
            )
        )
    return fields


def extract_members(parsed_file: ParsedJavaFile) -> MembersResult:
    """Extract ordered methods, constructors, and fields from a ParsedJavaFile."""
    members: list[TypeMember] = []
    stack: list[tuple[Node, tuple[str, ...]]] = [(parsed_file.root_node, ())]

    while stack:
        node, enclosing_names = stack.pop()
        node_type = node.type

        if node_type in _SKIPPED_BLOCKS:
            continue

        if node_type in TYPE_DECLARATION_NODE_KINDS:
            type_name = _extract_identifier_name(node)
            if type_name is None:
                continue
            next_enclosing = (*enclosing_names, type_name)
            body_node = node.child_by_field_name("body")
            if body_node is not None:
                stack.append((body_node, next_enclosing))
            else:
                for child in reversed(node.children):
                    stack.append((child, next_enclosing))
            continue

        containing_type = ".".join(enclosing_names) if enclosing_names else None

        if node_type == "method_declaration":
            if containing_type is not None:
                method = _extract_method(node, containing_type, parsed_file.relative_path)
                if method is not None:
                    members.append(method)
            continue

        if node_type == "constructor_declaration":
            if containing_type is not None:
                constructor = _extract_constructor(
                    node,
                    containing_type,
                    parsed_file.relative_path,
                    is_compact=False,
                )
                if constructor is not None:
                    members.append(constructor)
            continue

        if node_type == "compact_constructor_declaration":
            if containing_type is not None:
                constructor = _extract_constructor(
                    node,
                    containing_type,
                    parsed_file.relative_path,
                    is_compact=True,
                )
                if constructor is not None:
                    members.append(constructor)
            continue

        if node_type == "field_declaration":
            if containing_type is not None:
                members.extend(_extract_fields(node, containing_type, parsed_file.relative_path))
            continue

        for child in reversed(node.children):
            stack.append((child, enclosing_names))

    return MembersResult(
        relative_path=parsed_file.relative_path,
        members=tuple(members),
        has_syntax_errors=parsed_file.has_syntax_errors,
    )


class MemberExtractor:
    """Extracts methods, constructors, and fields from parsed Java ASTs."""

    def extract(self, parsed_file: ParsedJavaFile) -> MembersResult:
        """Extract members for a single ParsedJavaFile."""
        return extract_members(parsed_file)

    def extract_many(self, parsed_files: Iterable[ParsedJavaFile]) -> list[MembersResult]:
        """Extract members for multiple parsed Java files."""
        return [self.extract(parsed_file) for parsed_file in parsed_files]
