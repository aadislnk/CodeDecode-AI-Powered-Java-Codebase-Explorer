from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tree_sitter import Node
else:
    Node = Any


@dataclass(frozen=True, slots=True)
class SourceLocation:
    """1-based line/column coordinates and UTF-8 byte offsets for an AST span."""

    relative_path: Path
    start_line: int
    start_column: int
    end_line: int
    end_column: int
    start_byte: int
    end_byte: int


def extract_source_location(
    node: Node | None,
    relative_path: Path | str,
) -> SourceLocation | None:
    """Convert a Tree-sitter node's span into a 1-based SourceLocation."""
    if node is None:
        return None

    start_row, start_col = node.start_point
    end_row, end_col = node.end_point
    start_byte = max(0, int(node.start_byte))
    end_byte = max(start_byte, int(node.end_byte))

    return SourceLocation(
        relative_path=Path(relative_path),
        start_line=int(start_row) + 1,
        start_column=int(start_col) + 1,
        end_line=int(end_row) + 1,
        end_column=int(end_col) + 1,
        start_byte=start_byte,
        end_byte=end_byte,
    )


def slice_source_span(source: bytes | str, location: SourceLocation) -> str:
    """Extract the exact source text covered by location's UTF-8 byte offsets."""
    source_bytes = source.encode("utf-8") if isinstance(source, str) else source
    if location.start_byte < 0 or location.end_byte < location.start_byte:
        raise ValueError("Invalid byte offsets in SourceLocation.")
    if location.end_byte > len(source_bytes):
        raise ValueError("SourceLocation byte offsets exceed source length.")
    return source_bytes[location.start_byte : location.end_byte].decode("utf-8", errors="replace")
