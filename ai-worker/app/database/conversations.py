import logging
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout

from app.database.connection import Database

LOGGER = logging.getLogger(__name__)

DEFAULT_RECENT_MESSAGES_LIMIT = 20

_GET_CONVERSATION_SQL = """
SELECT
    id,
    owner_user_id,
    repository_id,
    title,
    created_at,
    updated_at
FROM conversations
WHERE id = %s
  AND (%s::uuid IS NULL OR repository_id = %s::uuid);
"""

_LIST_RECENT_MESSAGES_SQL = """
SELECT
    m.id,
    m.conversation_id,
    m.message_index,
    m.role,
    m.content,
    m.citations,
    m.job_id,
    m.created_at
FROM messages AS m
JOIN conversations AS c
  ON c.id = m.conversation_id
WHERE m.conversation_id = %s
  AND (%s::uuid IS NULL OR c.repository_id = %s::uuid)
  AND (%s::integer IS NULL OR m.message_index < %s::integer)
ORDER BY m.message_index DESC
LIMIT %s;
"""

_LOCK_CONVERSATION_FOR_UPDATE_SQL = """
SELECT id, repository_id
FROM conversations
WHERE id = %s
  AND repository_id = %s
FOR UPDATE;
"""

_GET_MESSAGE_BY_JOB_ID_SQL = """
SELECT
    id,
    conversation_id,
    message_index,
    role,
    content,
    citations,
    job_id,
    created_at
FROM messages
WHERE job_id = %s;
"""

_NEXT_MESSAGE_INDEX_SQL = """
SELECT COALESCE(MAX(message_index), -1) + 1 AS next_index
FROM messages
WHERE conversation_id = %s;
"""

_INSERT_ASSISTANT_MESSAGE_SQL = """
INSERT INTO messages (
    conversation_id,
    message_index,
    role,
    content,
    citations,
    job_id
)
VALUES (%s, %s, 'assistant', %s, %s, %s)
ON CONFLICT (job_id) DO NOTHING
RETURNING
    id,
    conversation_id,
    message_index,
    role,
    content,
    citations,
    job_id,
    created_at;
"""

_TOUCH_CONVERSATION_UPDATED_AT_SQL = """
UPDATE conversations
SET updated_at = now()
WHERE id = %s
  AND repository_id = %s;
"""


class ConversationStoreError(RuntimeError):
    """Base error raised for conversation/message persistence failures."""


class ConversationNotFoundError(ConversationStoreError):
    """Raised when the target conversation does not exist for the repository."""


class ConversationValidationError(ConversationStoreError):
    """Raised when conversation/message inputs fail validation."""


@dataclass(frozen=True, slots=True)
class ConversationRecord:
    """Conversation metadata loaded from PostgreSQL."""

    id: uuid.UUID
    owner_user_id: uuid.UUID
    repository_id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "ConversationRecord":
        """Map a PostgreSQL dict_row result into a ConversationRecord."""
        return cls(
            id=row["id"],
            owner_user_id=row["owner_user_id"],
            repository_id=row["repository_id"],
            title=row["title"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True, slots=True)
class MessageRecord:
    """Conversation message loaded from or persisted to PostgreSQL."""

    id: uuid.UUID
    conversation_id: uuid.UUID
    message_index: int
    role: str
    content: str
    citations: tuple[dict[str, Any], ...]
    job_id: uuid.UUID | None
    created_at: datetime

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "MessageRecord":
        """Map a PostgreSQL dict_row result into a MessageRecord."""
        raw_citations = row["citations"] or []
        citations = tuple(dict(item) for item in raw_citations if isinstance(item, Mapping))
        return cls(
            id=row["id"],
            conversation_id=row["conversation_id"],
            message_index=int(row["message_index"]),
            role=row["role"],
            content=row["content"],
            citations=citations,
            job_id=row["job_id"],
            created_at=row["created_at"],
        )


def _parse_uuid(value: uuid.UUID | str, *, field_name: str) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value).strip())
    except (ValueError, TypeError) as exc:
        raise ConversationValidationError(f"{field_name} must be a valid UUID.") from exc


def get_conversation_by_id(
    connection: Connection[Any],
    conversation_id: uuid.UUID | str,
    *,
    repository_id: uuid.UUID | str | None = None,
) -> ConversationRecord | None:
    """Load a conversation by ID, optionally scoped to repository_id."""
    conv_id = _parse_uuid(conversation_id, field_name="conversation_id")
    repo_id = (
        _parse_uuid(repository_id, field_name="repository_id")
        if repository_id is not None
        else None
    )

    try:
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(_GET_CONVERSATION_SQL, (conv_id, repo_id, repo_id))
            row = cursor.fetchone()
    except psycopg.Error as exc:
        LOGGER.exception("Failed to load conversation %s.", conv_id)
        raise ConversationStoreError(f"Failed to load conversation {conv_id}: {exc}") from exc

    return ConversationRecord.from_row(row) if row is not None else None


def list_recent_conversation_messages(
    connection: Connection[Any],
    conversation_id: uuid.UUID | str,
    *,
    limit: int = DEFAULT_RECENT_MESSAGES_LIMIT,
    repository_id: uuid.UUID | str | None = None,
    before_message_index: int | None = None,
) -> list[MessageRecord]:
    """Load up to limit recent messages ordered chronologically by message_index."""
    if limit <= 0:
        raise ConversationValidationError("limit must be greater than zero.")
    if before_message_index is not None and before_message_index < 0:
        raise ConversationValidationError("before_message_index must be non-negative.")

    conv_id = _parse_uuid(conversation_id, field_name="conversation_id")
    repo_id = (
        _parse_uuid(repository_id, field_name="repository_id")
        if repository_id is not None
        else None
    )

    try:
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                _LIST_RECENT_MESSAGES_SQL,
                (
                    conv_id,
                    repo_id,
                    repo_id,
                    before_message_index,
                    before_message_index,
                    limit,
                ),
            )
            rows = cursor.fetchall()
    except psycopg.Error as exc:
        LOGGER.exception("Failed to load messages for conversation %s.", conv_id)
        raise ConversationStoreError(
            f"Failed to load messages for conversation {conv_id}: {exc}"
        ) from exc

    records = [MessageRecord.from_row(row) for row in rows]
    records.reverse()
    return records


def save_assistant_message(
    connection: Connection[Any],
    *,
    conversation_id: uuid.UUID | str,
    repository_id: uuid.UUID | str,
    job_id: uuid.UUID | str,
    content: str,
    citations: Sequence[Mapping[str, Any]] | None = None,
) -> MessageRecord:
    """Persist an assistant reply idempotently for job_id with safe message_index locking."""
    conv_id = _parse_uuid(conversation_id, field_name="conversation_id")
    repo_id = _parse_uuid(repository_id, field_name="repository_id")
    resolved_job_id = _parse_uuid(job_id, field_name="job_id")

    if not isinstance(content, str) or not content.strip():
        raise ConversationValidationError("Assistant message content must not be blank.")
    normalized_content = content.strip()

    citation_list: list[dict[str, Any]] = []
    if citations is not None:
        for item in citations:
            if not isinstance(item, Mapping):
                raise ConversationValidationError("Each citation must be a mapping.")
            citation_list.append(dict(item))

    try:
        with connection.transaction():
            with connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute(_LOCK_CONVERSATION_FOR_UPDATE_SQL, (conv_id, repo_id))
                locked_conv = cursor.fetchone()
                if locked_conv is None:
                    raise ConversationNotFoundError(
                        f"Conversation {conv_id} was not found for repository {repo_id}."
                    )

                cursor.execute(_GET_MESSAGE_BY_JOB_ID_SQL, (resolved_job_id,))
                existing = cursor.fetchone()
                if existing is not None:
                    if existing["conversation_id"] != conv_id:
                        raise ConversationStoreError(
                            f"Job {resolved_job_id} is already linked to a different conversation."
                        )
                    return MessageRecord.from_row(existing)

                cursor.execute(_NEXT_MESSAGE_INDEX_SQL, (conv_id,))
                next_index = int(cursor.fetchone()["next_index"])

                cursor.execute(
                    _INSERT_ASSISTANT_MESSAGE_SQL,
                    (
                        conv_id,
                        next_index,
                        normalized_content,
                        Jsonb(citation_list),
                        resolved_job_id,
                    ),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    cursor.execute(_GET_MESSAGE_BY_JOB_ID_SQL, (resolved_job_id,))
                    inserted = cursor.fetchone()
                    if inserted is None:
                        raise ConversationStoreError(
                            f"Failed to persist assistant message for job {resolved_job_id}."
                        )
                    return MessageRecord.from_row(inserted)

                cursor.execute(_TOUCH_CONVERSATION_UPDATED_AT_SQL, (conv_id, repo_id))
                return MessageRecord.from_row(inserted)
    except ConversationStoreError:
        raise
    except psycopg.Error as exc:
        LOGGER.exception(
            "Failed to save assistant message for conversation %s (job %s).",
            conv_id,
            resolved_job_id,
        )
        raise ConversationStoreError(
            f"Failed to save assistant message for conversation {conv_id}: {exc}"
        ) from exc


class ConversationStore:
    """Manages PostgreSQL reads and idempotent assistant replies for conversations."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def get_conversation(
        self,
        conversation_id: uuid.UUID | str,
        *,
        repository_id: uuid.UUID | str | None = None,
    ) -> ConversationRecord | None:
        """Load conversation metadata by ID, optionally scoped to repository_id."""
        try:
            with self._database.connection() as connection:
                return get_conversation_by_id(
                    connection,
                    conversation_id,
                    repository_id=repository_id,
                )
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception("Database error loading conversation %s.", conversation_id)
            raise ConversationStoreError(
                f"Database error loading conversation {conversation_id}: {exc}"
            ) from exc

    def list_recent_messages(
        self,
        conversation_id: uuid.UUID | str,
        *,
        limit: int = DEFAULT_RECENT_MESSAGES_LIMIT,
        repository_id: uuid.UUID | str | None = None,
        before_message_index: int | None = None,
    ) -> list[MessageRecord]:
        """Load recent messages ordered chronologically by message_index."""
        try:
            with self._database.connection() as connection:
                return list_recent_conversation_messages(
                    connection,
                    conversation_id,
                    limit=limit,
                    repository_id=repository_id,
                    before_message_index=before_message_index,
                )
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception("Database error loading messages for %s.", conversation_id)
            raise ConversationStoreError(
                f"Database error loading messages for {conversation_id}: {exc}"
            ) from exc

    def save_assistant_message(
        self,
        *,
        conversation_id: uuid.UUID | str,
        repository_id: uuid.UUID | str,
        job_id: uuid.UUID | str,
        content: str,
        citations: Sequence[Mapping[str, Any]] | None = None,
    ) -> MessageRecord:
        """Persist an assistant reply idempotently for job_id."""
        try:
            with self._database.connection() as connection:
                return save_assistant_message(
                    connection,
                    conversation_id=conversation_id,
                    repository_id=repository_id,
                    job_id=job_id,
                    content=content,
                    citations=citations,
                )
        except (PoolTimeout, psycopg.Error) as exc:
            LOGGER.exception(
                "Database error saving assistant message for conversation %s.",
                conversation_id,
            )
            raise ConversationStoreError(
                f"Database error saving assistant message for {conversation_id}: {exc}"
            ) from exc
