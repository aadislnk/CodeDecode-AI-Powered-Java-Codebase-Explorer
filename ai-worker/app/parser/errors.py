from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from app.parser.locations import SourceLocation


class AnalysisErrorCategory(StrEnum):
    """Structured categories for parsing, syntax, and extraction issues."""

    FILE_READ_ERROR = "file_read_error"
    SYNTAX_ERROR = "syntax_error"
    UNSUPPORTED_SYNTAX = "unsupported_syntax"
    EXTRACTION_ERROR = "extraction_error"


@dataclass(frozen=True, slots=True)
class JavaAnalysisIssue:
    """Structured per-file error or unsupported-construct record for indexing results."""

    relative_path: Path
    category: AnalysisErrorCategory
    message: str
    location: SourceLocation | None = None
    partially_parsed: bool = False
