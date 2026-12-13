from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.analysis.package_imports import PackageAndImportsResult, extract_package_and_imports
from app.analysis.type_declarations import TYPE_DECLARATION_NODE_KINDS
from app.parser.locations import SourceLocation, extract_source_location
from app.parser.source_parser import ParsedJavaFile

if TYPE_CHECKING:
    from tree_sitter import Node
else:
    Node = Any

_PRIMITIVE_OR_VOID_TYPES: frozenset[str] = frozenset(
    {
        "void_type",
        "integral_type",
        "floating_point_type",
        "boolean_type",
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


class DependencyType(StrEnum):
    """Syntactic class-level dependency kinds extracted from Java ASTs."""

    EXTENDS = "EXTENDS"
    IMPLEMENTS = "IMPLEMENTS"
    FIELD_TYPE = "FIELD_TYPE"
    METHOD_RETURN_TYPE = "METHOD_RETURN_TYPE"
    METHOD_PARAMETER_TYPE = "METHOD_PARAMETER_TYPE"
    CONSTRUCTOR_PARAMETER_TYPE = "CONSTRUCTOR_PARAMETER_TYPE"


@dataclass(frozen=True, slots=True)
class ClassDependency:
    """Represents a syntactic dependency from a source class to a target type."""

    source_type: str
    source_qualified_name: str
    target_type: str
    target_qualified_name: str | None
    dependency_type: DependencyType
    location: SourceLocation


@dataclass(frozen=True, slots=True)
class DependenciesResult:
    """Extracted class-level dependencies for a single parsed Java source file."""

    relative_path: Path
    package_name: str | None
    dependencies: tuple[ClassDependency, ...]
    has_syntax_errors: bool


def _node_text(node: Node | None) -> str | None:
    if node is None or node.is_missing or node.type == "ERROR":
        return None
    raw = node.text
    if raw is None:
        return None
    text = raw.decode("utf-8", errors="replace").strip()
    return text if text else None


def _extract_identifier_name(node: Node) -> str | None:
    name_node = node.child_by_field_name("name")
    if name_node is None:
        for child in node.children:
            if child.type == "identifier":
                name_node = child
                break
    return _node_text(name_node)


def _extract_type_parameter_names(node: Node) -> frozenset[str]:
    type_params_node = node.child_by_field_name("type_parameters")
    if type_params_node is None:
        for child in node.children:
            if child.type == "type_parameters":
                type_params_node = child
                break
    if type_params_node is None:
        return frozenset()

    names: set[str] = set()
    for child in type_params_node.children:
        if child.type == "type_parameter":
            name = _extract_identifier_name(child)
            if name is not None:
                names.add(name)
            else:
                for tp_child in child.children:
                    if tp_child.type == "type_identifier":
                        tp_name = _node_text(tp_child)
                        if tp_name is not None:
                            names.add(tp_name)
                        break
    return frozenset(names)


def _build_exact_import_map(package_and_imports: PackageAndImportsResult) -> dict[str, str]:
    exact_imports: dict[str, str] = {}
    for imp in package_and_imports.imports:
        if imp.is_static or imp.is_wildcard:
            continue
        simple_name = imp.target_name.rsplit(".", 1)[-1]
        exact_imports.setdefault(simple_name, imp.target_name)
    return exact_imports


def _resolve_target_qualified_name(
    target_type: str,
    exact_imports: dict[str, str],
) -> str | None:
    if "." in target_type:
        head, tail = target_type.split(".", 1)
        if head in exact_imports:
            return f"{exact_imports[head]}.{tail}"
        return target_type
    return exact_imports.get(target_type)


def _extract_scoped_type_name(node: Node) -> str | None:
    parts: list[str] = []
    stack: list[Node] = [node]
    while stack:
        current = stack.pop()
        if current.is_missing or current.type == "ERROR":
            return None
        if current.type in ("type_identifier", "identifier"):
            part = _node_text(current)
            if part is not None:
                parts.append(part)
        elif current.type == "scoped_type_identifier":
            stack.extend(reversed(current.children))
        elif current.type == "generic_type":
            for child in current.children:
                if child.type in ("type_identifier", "scoped_type_identifier"):
                    stack.append(child)
                    break
    return ".".join(parts) if parts else None


def _collect_referenced_type_nodes(
    root_type_node: Node | None,
    type_param_names: frozenset[str],
) -> list[tuple[str, Node]]:
    """Extract (target_type_name, ast_node) pairs from a type AST node."""
    if root_type_node is None or root_type_node.is_missing or root_type_node.type == "ERROR":
        return []

    references: list[tuple[str, Node]] = []
    stack: list[Node] = [root_type_node]

    while stack:
        node = stack.pop()
        node_type = node.type
        if node.is_missing or node_type == "ERROR" or node_type in _PRIMITIVE_OR_VOID_TYPES:
            continue

        if node_type == "type_identifier":
            name = _node_text(node)
            if name is not None and name not in type_param_names:
                references.append((name, node))
            continue

        if node_type == "scoped_type_identifier":
            scoped_name = _extract_scoped_type_name(node)
            if scoped_name is not None:
                references.append((scoped_name, node))
            for child in reversed(node.children):
                if child.type == "generic_type":
                    type_args = child.child_by_field_name("type_arguments")
                    if type_args is not None:
                        stack.append(type_args)
            continue

        if node_type == "generic_type":
            type_args: Node | None = None
            base_type: Node | None = None
            for child in node.children:
                if child.type == "type_arguments":
                    type_args = child
                elif base_type is None and child.type in ("type_identifier", "scoped_type_identifier"):
                    base_type = child
            if type_args is not None:
                stack.append(type_args)
            if base_type is not None:
                stack.append(base_type)
            continue

        if node_type == "array_type":
            element = node.child_by_field_name("element")
            if element is not None:
                stack.append(element)
            else:
                for child in reversed(node.children):
                    if child.type != "dimensions":
                        stack.append(child)
            continue

        for child in reversed(node.children):
            stack.append(child)

    return references


def _extract_super_type_dependencies(
    type_node: Node,
    *,
    source_type: str,
    source_qualified_name: str,
    relative_path: Path,
    exact_imports: dict[str, str],
    type_param_names: frozenset[str],
) -> list[tuple[DependencyType, str, Node]]:
    extracted: list[tuple[DependencyType, str, Node]] = []

    superclass_node = type_node.child_by_field_name("superclass")
    if superclass_node is not None:
        for target_name, ref_node in _collect_referenced_type_nodes(superclass_node, type_param_names):
            extracted.append((DependencyType.EXTENDS, target_name, ref_node))

    interfaces_node = type_node.child_by_field_name("interfaces")
    if interfaces_node is not None:
        for target_name, ref_node in _collect_referenced_type_nodes(interfaces_node, type_param_names):
            extracted.append((DependencyType.IMPLEMENTS, target_name, ref_node))

    for child in type_node.children:
        if child.type == "extends_interfaces":
            for target_name, ref_node in _collect_referenced_type_nodes(child, type_param_names):
                extracted.append((DependencyType.EXTENDS, target_name, ref_node))
        elif child.type == "superclass" and superclass_node is None:
            for target_name, ref_node in _collect_referenced_type_nodes(child, type_param_names):
                extracted.append((DependencyType.EXTENDS, target_name, ref_node))
        elif child.type == "super_interfaces" and interfaces_node is None:
            for target_name, ref_node in _collect_referenced_type_nodes(child, type_param_names):
                extracted.append((DependencyType.IMPLEMENTS, target_name, ref_node))

    return extracted


def _extract_parameter_dependencies(
    declaration_node: Node,
    *,
    dependency_type: DependencyType,
    type_param_names: frozenset[str],
) -> list[tuple[DependencyType, str, Node]]:
    params_node = declaration_node.child_by_field_name("parameters")
    if params_node is None:
        for child in declaration_node.children:
            if child.type == "formal_parameters":
                params_node = child
                break
    if params_node is None:
        return []

    extracted: list[tuple[DependencyType, str, Node]] = []
    for child in params_node.children:
        if child.type == "formal_parameter":
            type_node = child.child_by_field_name("type")
            for target_name, ref_node in _collect_referenced_type_nodes(type_node, type_param_names):
                extracted.append((dependency_type, target_name, ref_node))
        elif child.type == "spread_parameter":
            for spread_child in child.children:
                if spread_child.type not in ("modifiers", "variable_declarator", "...", "ERROR"):
                    for target_name, ref_node in _collect_referenced_type_nodes(
                        spread_child,
                        type_param_names,
                    ):
                        extracted.append((dependency_type, target_name, ref_node))
                    break
    return extracted


def extract_dependencies(
    parsed_file: ParsedJavaFile,
    *,
    package_and_imports: PackageAndImportsResult | None = None,
) -> DependenciesResult:
    """Extract deduplicated syntactic class-level dependencies from a ParsedJavaFile."""
    pkg_info = (
        package_and_imports
        if package_and_imports is not None
        else extract_package_and_imports(parsed_file)
    )
    package_name = pkg_info.package_name
    exact_imports = _build_exact_import_map(pkg_info)

    dependencies: list[ClassDependency] = []
    seen_keys: set[tuple[str, str, DependencyType]] = set()

    def record_dependency(
        source_type: str,
        source_qualified_name: str,
        dep_type: DependencyType,
        target_name: str,
        ref_node: Node,
    ) -> None:
        dedup_key = (source_type, target_name, dep_type)
        if dedup_key in seen_keys:
            return
        location = extract_source_location(ref_node, parsed_file.relative_path)
        if location is None:
            return
        seen_keys.add(dedup_key)
        dependencies.append(
            ClassDependency(
                source_type=source_type,
                source_qualified_name=source_qualified_name,
                target_type=target_name,
                target_qualified_name=_resolve_target_qualified_name(target_name, exact_imports),
                dependency_type=dep_type,
                location=location,
            )
        )

    stack: list[tuple[Node, tuple[str, ...], frozenset[str]]] = [
        (parsed_file.root_node, (), frozenset())
    ]

    while stack:
        node, enclosing_names, enclosing_type_params = stack.pop()
        node_type = node.type

        if node_type in _SKIPPED_BLOCKS:
            continue

        if node_type in TYPE_DECLARATION_NODE_KINDS:
            simple_name = _extract_identifier_name(node)
            if simple_name is None:
                continue

            next_enclosing = (*enclosing_names, simple_name)
            source_type = ".".join(next_enclosing)
            source_qualified_name = (
                f"{package_name}.{source_type}" if package_name else source_type
            )
            type_params = enclosing_type_params | _extract_type_parameter_names(node)

            for dep_type, target_name, ref_node in _extract_super_type_dependencies(
                node,
                source_type=source_type,
                source_qualified_name=source_qualified_name,
                relative_path=parsed_file.relative_path,
                exact_imports=exact_imports,
                type_param_names=type_params,
            ):
                record_dependency(source_type, source_qualified_name, dep_type, target_name, ref_node)

            body_node = node.child_by_field_name("body")
            if body_node is not None:
                stack.append((body_node, next_enclosing, type_params))
            else:
                for child in reversed(node.children):
                    stack.append((child, next_enclosing, type_params))
            continue

        if not enclosing_names:
            for child in reversed(node.children):
                stack.append((child, enclosing_names, enclosing_type_params))
            continue

        source_type = ".".join(enclosing_names)
        source_qualified_name = (
            f"{package_name}.{source_type}" if package_name else source_type
        )

        if node_type == "field_declaration":
            field_type_node = node.child_by_field_name("type")
            for target_name, ref_node in _collect_referenced_type_nodes(
                field_type_node,
                enclosing_type_params,
            ):
                record_dependency(
                    source_type,
                    source_qualified_name,
                    DependencyType.FIELD_TYPE,
                    target_name,
                    ref_node,
                )
            continue

        if node_type == "method_declaration":
            method_type_params = enclosing_type_params | _extract_type_parameter_names(node)
            return_type_node = node.child_by_field_name("type")
            for target_name, ref_node in _collect_referenced_type_nodes(
                return_type_node,
                method_type_params,
            ):
                record_dependency(
                    source_type,
                    source_qualified_name,
                    DependencyType.METHOD_RETURN_TYPE,
                    target_name,
                    ref_node,
                )
            for dep_type, target_name, ref_node in _extract_parameter_dependencies(
                node,
                dependency_type=DependencyType.METHOD_PARAMETER_TYPE,
                type_param_names=method_type_params,
            ):
                record_dependency(source_type, source_qualified_name, dep_type, target_name, ref_node)
            continue

        if node_type == "constructor_declaration":
            ctor_type_params = enclosing_type_params | _extract_type_parameter_names(node)
            for dep_type, target_name, ref_node in _extract_parameter_dependencies(
                node,
                dependency_type=DependencyType.CONSTRUCTOR_PARAMETER_TYPE,
                type_param_names=ctor_type_params,
            ):
                record_dependency(source_type, source_qualified_name, dep_type, target_name, ref_node)
            continue

        for child in reversed(node.children):
            stack.append((child, enclosing_names, enclosing_type_params))

    return DependenciesResult(
        relative_path=parsed_file.relative_path,
        package_name=package_name,
        dependencies=tuple(dependencies),
        has_syntax_errors=parsed_file.has_syntax_errors,
    )


class DependencyExtractor:
    """Extracts syntactic class-level dependencies from parsed Java ASTs."""

    def extract(
        self,
        parsed_file: ParsedJavaFile,
        *,
        package_and_imports: PackageAndImportsResult | None = None,
    ) -> DependenciesResult:
        """Extract class-level dependencies for a single ParsedJavaFile."""
        return extract_dependencies(parsed_file, package_and_imports=package_and_imports)

    def extract_many(self, parsed_files: Iterable[ParsedJavaFile]) -> list[DependenciesResult]:
        """Extract class-level dependencies for multiple parsed Java files."""
        return [self.extract(parsed_file) for parsed_file in parsed_files]
