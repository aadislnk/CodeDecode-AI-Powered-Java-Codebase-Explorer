from functools import lru_cache
from threading import Lock
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tree_sitter import Language, Parser, Tree
else:
    try:
        import tree_sitter_java
        from tree_sitter import Language, Parser, Tree
    except ImportError as exc:  # pragma: no cover - handled at initialization
        tree_sitter_java = None
        Language = Any
        Parser = Any
        Tree = Any
        _IMPORT_ERROR: ImportError | None = exc
    else:
        _IMPORT_ERROR = None

if TYPE_CHECKING:
    import tree_sitter_java
    _IMPORT_ERROR: ImportError | None = None


class JavaParserError(RuntimeError):
    """Base error raised by the Tree-sitter Java parser."""


class JavaParserInitializationError(JavaParserError):
    """Raised when the Tree-sitter runtime or Java grammar cannot be initialized."""


class JavaParseError(JavaParserError):
    """Raised when Java source input is invalid or cannot be parsed."""


@lru_cache(maxsize=1)
def load_java_language() -> "Language":
    """Load and cache the compiled Tree-sitter Java language grammar."""
    if _IMPORT_ERROR is not None:
        raise JavaParserInitializationError(
            "Tree-sitter Java dependencies ('tree-sitter', 'tree-sitter-java') are not installed."
        ) from _IMPORT_ERROR

    try:
        return Language(tree_sitter_java.language())
    except Exception as exc:
        raise JavaParserInitializationError(
            f"Failed to initialize the Tree-sitter Java grammar: {exc}"
        ) from exc


class JavaParser:
    """Reusable Tree-sitter parser configured with the Java grammar."""

    def __init__(self, language: "Language | None" = None) -> None:
        if _IMPORT_ERROR is not None:
            raise JavaParserInitializationError(
                "Tree-sitter Java dependencies ('tree-sitter', 'tree-sitter-java') are not installed."
            ) from _IMPORT_ERROR

        resolved_language = language if language is not None else load_java_language()
        try:
            self._language = resolved_language
            self._parser: Parser = Parser(resolved_language)
        except Exception as exc:
            raise JavaParserInitializationError(
                f"Failed to create the Tree-sitter Java parser: {exc}"
            ) from exc
        self._parse_lock = Lock()

    @property
    def language(self) -> "Language":
        """Return the Tree-sitter Java Language instance used by this parser."""
        return self._language

    def parse(self, source_code: str) -> "Tree":
        """Parse Java source text into a Tree-sitter syntax tree."""
        if not isinstance(source_code, str):
            raise JavaParseError("source_code must be a string.")

        try:
            source_bytes = source_code.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise JavaParseError("source_code could not be encoded as UTF-8.") from exc

        with self._parse_lock:
            try:
                tree = self._parser.parse(source_bytes)
            except Exception as exc:
                raise JavaParseError(f"Tree-sitter failed to parse Java source: {exc}") from exc

        if tree is None or tree.root_node is None:
            raise JavaParseError("Tree-sitter returned an empty syntax tree.")
        return tree


@lru_cache(maxsize=1)
def get_java_parser() -> JavaParser:
    """Return a shared, reusable JavaParser instance."""
    return JavaParser()
