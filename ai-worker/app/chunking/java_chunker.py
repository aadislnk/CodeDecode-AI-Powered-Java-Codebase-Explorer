import hashlib
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from app.analysis.members import ConstructorMember, FieldMember, MethodMember
from app.analysis.type_declarations import TypeDeclaration
from app.config import settings
from app.database.java_index import ExtractedJavaFile
from app.parser.locations import SourceLocation, slice_source_span


class ChunkType(StrEnum):
    """Supported Java-aware code chunk categories."""

    CLASS = "CLASS"
    METHOD = "METHOD"
    CONSTRUCTOR = "CONSTRUCTOR"
    FIELD = "FIELD"


@dataclass(frozen=True, slots=True)
class CodeChunk:
    """Represents a structure-aware Java source code chunk ready for persistence."""

    repository_id: uuid.UUID
    source_file_id: uuid.UUID
    class_id: uuid.UUID | None
    chunk_index: int
    chunk_type: ChunkType
    chunk_name: str
    relative_path: Path
    start_line: int
    end_line: int
    start_byte: int
    end_byte: int
    content: str
    content_hash: str
    metadata: dict[str, Any]
    part_index: int = 1
    part_count: int = 1


@dataclass(frozen=True, slots=True)
class _RawChunkCandidate:
    chunk_type: ChunkType
    chunk_name: str
    class_id: uuid.UUID | None
    class_qualified_name: str | None
    modifiers: tuple[str, ...]
    location: SourceLocation
    content: str


def _compute_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _qualified_name(package_name: str | None, nested_name: str) -> str:
    return f"{package_name}.{nested_name}" if package_name else nested_name


def _member_chunk_name(member: MethodMember | ConstructorMember | FieldMember) -> str:
    if isinstance(member, FieldMember):
        return f"{member.containing_type}.{member.name}"
    params = ",".join(param.declared_type for param in member.parameters)
    return f"{member.containing_type}.{member.name}({params})"


def _split_oversized_content(
    content: str,
    *,
    base_start_line: int,
    max_chars: int,
    overlap_lines: int,
) -> list[tuple[str, int, int]]:
    """Split oversized declaration text along line boundaries, preserving line numbers."""
    if len(content) <= max_chars:
        line_count = max(1, len(content.splitlines()))
        return [(content, base_start_line, base_start_line + line_count - 1)]

    lines = content.splitlines(keepends=True)
    if not lines:
        return []

    parts: list[tuple[str, int, int]] = []
    idx = 0
    total_lines = len(lines)

    while idx < total_lines:
        start_idx = idx
        char_count = 0
        while idx < total_lines:
            next_line = lines[idx]
            if idx > start_idx and char_count + len(next_line) > max_chars:
                break
            char_count += len(next_line)
            idx += 1
            if char_count >= max_chars:
                break

        chunk_text = "".join(lines[start_idx:idx])
        if chunk_text.strip():
            part_start_line = base_start_line + start_idx
            part_end_line = base_start_line + idx - 1
            parts.append((chunk_text, part_start_line, part_end_line))

        if idx >= total_lines:
            break

        if overlap_lines > 0:
            next_start = max(start_idx + 1, idx - overlap_lines)
            idx = next_start

    return parts


def _safe_slice(source_bytes: bytes, location: SourceLocation) -> str | None:
    try:
        sliced = slice_source_span(source_bytes, location)
    except ValueError:
        return None
    return sliced if sliced.strip() else None


class JavaCodeChunker:
    """Generates structure-aware Java code chunks from extracted AST structures."""

    def __init__(
        self,
        *,
        max_chunk_chars: int = settings.CODE_CHUNK_MAX_CHARS,
        overlap_lines: int = settings.CODE_CHUNK_OVERLAP_LINES,
    ) -> None:
        if max_chunk_chars <= 0:
            raise ValueError("max_chunk_chars must be greater than zero.")
        if overlap_lines < 0:
            raise ValueError("overlap_lines must be non-negative.")

        self._max_chunk_chars = max_chunk_chars
        self._overlap_lines = overlap_lines

    def chunk_file(
        self,
        *,
        repository_id: uuid.UUID,
        source_file_id: uuid.UUID,
        extracted: ExtractedJavaFile,
        class_ids_by_nested_name: Mapping[str, uuid.UUID] | None = None,
    ) -> list[CodeChunk]:
        """Convert extracted types and members of a Java file into ordered CodeChunks."""
        if not extracted.source_content or not extracted.source_content.strip():
            return []

        normalized_source = extracted.source_content.lstrip("\ufeff")
        source_bytes = normalized_source.encode("utf-8")
        package_name = extracted.package_and_imports.package_name
        class_id_map = class_ids_by_nested_name or {}

        candidates: list[_RawChunkCandidate] = []
        seen_spans: set[tuple[ChunkType, uuid.UUID | None, int, int, int, int]] = set()

        for decl in extracted.type_declarations.declarations:
            self._append_type_candidate(
                decl,
                package_name=package_name,
                class_id_map=class_id_map,
                source_bytes=source_bytes,
                candidates=candidates,
                seen_spans=seen_spans,
            )

        for member in extracted.members.members:
            self._append_member_candidate(
                member,
                package_name=package_name,
                class_id_map=class_id_map,
                source_bytes=source_bytes,
                candidates=candidates,
                seen_spans=seen_spans,
            )

        chunks: list[CodeChunk] = []
        chunk_index = 0
        rel_path_posix = extracted.relative_path.as_posix()

        for candidate in candidates:
            parts = _split_oversized_content(
                candidate.content,
                base_start_line=candidate.location.start_line,
                max_chars=self._max_chunk_chars,
                overlap_lines=self._overlap_lines,
            )
            part_count = len(parts)
            for part_pos, (part_content, part_start, part_end) in enumerate(parts, start=1):
                metadata: dict[str, Any] = {
                    "chunk_type": candidate.chunk_type.value,
                    "chunk_name": candidate.chunk_name,
                    "relative_path": rel_path_posix,
                    "class_qualified_name": candidate.class_qualified_name,
                    "modifiers": list(candidate.modifiers),
                    "part_index": part_pos,
                    "part_count": part_count,
                    "start_byte": candidate.location.start_byte,
                    "end_byte": candidate.location.end_byte,
                }
                chunks.append(
                    CodeChunk(
                        repository_id=repository_id,
                        source_file_id=source_file_id,
                        class_id=candidate.class_id,
                        chunk_index=chunk_index,
                        chunk_type=candidate.chunk_type,
                        chunk_name=candidate.chunk_name,
                        relative_path=extracted.relative_path,
                        start_line=part_start,
                        end_line=part_end,
                        start_byte=candidate.location.start_byte,
                        end_byte=candidate.location.end_byte,
                        content=part_content,
                        content_hash=_compute_hash(part_content),
                        metadata=metadata,
                        part_index=part_pos,
                        part_count=part_count,
                    )
                )
                chunk_index += 1

        return chunks

    @staticmethod
    def _append_type_candidate(
        decl: TypeDeclaration,
        *,
        package_name: str | None,
        class_id_map: Mapping[str, uuid.UUID],
        source_bytes: bytes,
        candidates: list[_RawChunkCandidate],
        seen_spans: set[tuple[ChunkType, uuid.UUID | None, int, int, int, int]],
    ) -> None:
        content = _safe_slice(source_bytes, decl.location)
        if content is None:
            return
        class_id = class_id_map.get(decl.nested_name)
        dedup_key = (
            ChunkType.CLASS,
            class_id,
            decl.location.start_line,
            decl.location.end_line,
            decl.location.start_byte,
            decl.location.end_byte,
        )
        if dedup_key in seen_spans:
            return
        seen_spans.add(dedup_key)
        candidates.append(
            _RawChunkCandidate(
                chunk_type=ChunkType.CLASS,
                chunk_name=decl.nested_name,
                class_id=class_id,
                class_qualified_name=_qualified_name(package_name, decl.nested_name),
                modifiers=decl.modifiers,
                location=decl.location,
                content=content,
            )
        )

    @staticmethod
    def _append_member_candidate(
        member: MethodMember | ConstructorMember | FieldMember,
        *,
        package_name: str | None,
        class_id_map: Mapping[str, uuid.UUID],
        source_bytes: bytes,
        candidates: list[_RawChunkCandidate],
        seen_spans: set[tuple[ChunkType, uuid.UUID | None, int, int, int, int]],
    ) -> None:
        content = _safe_slice(source_bytes, member.location)
        if content is None:
            return

        if isinstance(member, MethodMember):
            chunk_type = ChunkType.METHOD
        elif isinstance(member, ConstructorMember):
            chunk_type = ChunkType.CONSTRUCTOR
        else:
            chunk_type = ChunkType.FIELD

        class_id = class_id_map.get(member.containing_type)
        dedup_key = (
            chunk_type,
            class_id,
            member.location.start_line,
            member.location.end_line,
            member.location.start_byte,
            member.location.end_byte,
        )
        if dedup_key in seen_spans:
            return
        seen_spans.add(dedup_key)
        candidates.append(
            _RawChunkCandidate(
                chunk_type=chunk_type,
                chunk_name=_member_chunk_name(member),
                class_id=class_id,
                class_qualified_name=_qualified_name(package_name, member.containing_type),
                modifiers=member.modifiers,
                location=member.location,
                content=content,
            )
        )
