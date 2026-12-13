import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import settings
from app.database.connection import Database

_MARK_JOB_SUCCEEDED_SQL = """
UPDATE indexing_jobs
SET status = 'succeeded',
    last_error = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    completed_at = now(),
    updated_at = now()
WHERE id = %s
  AND claim_token = %s
  AND status = 'processing'
RETURNING id;
"""

_MARK_JOB_SUCCEEDED_WITH_RESULT_SQL = """
UPDATE indexing_jobs
SET status = 'succeeded',
    result = %s,
    last_error = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    completed_at = now(),
    updated_at = now()
WHERE id = %s
  AND claim_token = %s
  AND status = 'processing'
RETURNING id;
"""

_MARK_JOB_FAILED_SQL = """
UPDATE indexing_jobs
SET status = 'failed',
    last_error = %s,
    claim_token = NULL,
    lease_expires_at = NULL,
    completed_at = now(),
    updated_at = now()
WHERE id = %s
  AND claim_token = %s
  AND status = 'processing'
RETURNING id;
"""

_RECORD_JOB_FAILURE_SQL = """
UPDATE indexing_jobs
SET status = CASE
        WHEN %s AND attempt_count < max_attempts THEN 'retry_wait'
        ELSE 'failed'
    END,
    available_at = CASE
        WHEN %s AND attempt_count < max_attempts THEN
            now() + make_interval(
                secs => LEAST(
                    %s::double precision,
                    %s::double precision * power(2.0, LEAST(GREATEST(attempt_count - 1, 0), 30))
                )
            )
        ELSE available_at
    END,
    completed_at = CASE
        WHEN %s AND attempt_count < max_attempts THEN NULL
        ELSE now()
    END,
    last_error = %s,
    claim_token = NULL,
    lease_expires_at = NULL,
    updated_at = now()
WHERE id = %s
  AND claim_token = %s
  AND status = 'processing'
RETURNING
    id,
    status,
    attempt_count,
    max_attempts,
    available_at,
    completed_at,
    updated_at;
"""


@dataclass(frozen=True, slots=True)
class JobFailureResult:
    """Outcome of recording a claimed job failure."""

    job_id: uuid.UUID
    status: str
    attempt_count: int
    max_attempts: int
    available_at: datetime
    completed_at: datetime | None
    updated_at: datetime

    @property
    def will_retry(self) -> bool:
        """Return True when the job transitioned to retry_wait."""
        return self.status == "retry_wait"

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "JobFailureResult":
        """Map a PostgreSQL dict_row result into a JobFailureResult."""
        return cls(
            job_id=row["id"],
            status=row["status"],
            attempt_count=row["attempt_count"],
            max_attempts=row["max_attempts"],
            available_at=row["available_at"],
            completed_at=row["completed_at"],
            updated_at=row["updated_at"],
        )


def _normalize_error_message(
    error_message: str | None,
    *,
    max_length: int = settings.INDEXING_JOB_MAX_ERROR_LENGTH,
) -> str | None:
    if max_length <= 0:
        raise ValueError("max_length must be greater than zero.")
    if error_message is None:
        return None
    normalized = error_message.strip()
    if not normalized:
        return None
    if len(normalized) <= max_length:
        return normalized
    if max_length <= 3:
        return normalized[:max_length]
    return f"{normalized[: max_length - 3]}..."


def _validate_backoff(base_delay_seconds: float, max_delay_seconds: float) -> None:
    if base_delay_seconds <= 0:
        raise ValueError("base_delay_seconds must be greater than zero.")
    if max_delay_seconds < base_delay_seconds:
        raise ValueError("max_delay_seconds must be greater than or equal to base_delay_seconds.")


def mark_indexing_job_succeeded(
    connection: Connection[Any],
    *,
    job_id: uuid.UUID,
    claim_token: uuid.UUID,
) -> bool:
    """Transition a claimed processing job to succeeded if its claim is still valid."""
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(_MARK_JOB_SUCCEEDED_SQL, (job_id, claim_token))
            return cursor.fetchone() is not None


def mark_indexing_job_succeeded_with_result(
    connection: Connection[Any],
    *,
    job_id: uuid.UUID,
    claim_token: uuid.UUID,
    result: Mapping[str, Any],
) -> bool:
    """Transition a claimed job to succeeded and store a JSONB result object."""
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                _MARK_JOB_SUCCEEDED_WITH_RESULT_SQL,
                (Jsonb(dict(result)), job_id, claim_token),
            )
            return cursor.fetchone() is not None


def mark_indexing_job_failed(
    connection: Connection[Any],
    *,
    job_id: uuid.UUID,
    claim_token: uuid.UUID,
    error_message: str | None = None,
    max_error_length: int = settings.INDEXING_JOB_MAX_ERROR_LENGTH,
) -> bool:
    """Transition a claimed processing job directly to failed if its claim is still valid."""
    normalized_error = _normalize_error_message(error_message, max_length=max_error_length)

    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                _MARK_JOB_FAILED_SQL,
                (normalized_error, job_id, claim_token),
            )
            return cursor.fetchone() is not None


def record_indexing_job_failure(
    connection: Connection[Any],
    *,
    job_id: uuid.UUID,
    claim_token: uuid.UUID,
    error_message: str | None = None,
    retryable: bool = True,
    base_delay_seconds: float = settings.INDEXING_JOB_RETRY_BASE_DELAY_SECONDS,
    max_delay_seconds: float = settings.INDEXING_JOB_RETRY_MAX_DELAY_SECONDS,
    max_error_length: int = settings.INDEXING_JOB_MAX_ERROR_LENGTH,
) -> JobFailureResult | None:
    """Transition a failed processing job to retry_wait or failed if its claim is valid."""
    _validate_backoff(base_delay_seconds, max_delay_seconds)
    normalized_error = _normalize_error_message(error_message, max_length=max_error_length)

    with connection.transaction():
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                _RECORD_JOB_FAILURE_SQL,
                (
                    retryable,
                    retryable,
                    float(max_delay_seconds),
                    float(base_delay_seconds),
                    retryable,
                    normalized_error,
                    job_id,
                    claim_token,
                ),
            )
            row = cursor.fetchone()

    if row is None:
        return None
    return JobFailureResult.from_row(row)


class JobLifecycleUpdater:
    """Updates lifecycle state for claimed indexing jobs."""

    def __init__(
        self,
        database: Database,
        *,
        base_delay_seconds: float = settings.INDEXING_JOB_RETRY_BASE_DELAY_SECONDS,
        max_delay_seconds: float = settings.INDEXING_JOB_RETRY_MAX_DELAY_SECONDS,
        max_error_length: int = settings.INDEXING_JOB_MAX_ERROR_LENGTH,
    ) -> None:
        _validate_backoff(base_delay_seconds, max_delay_seconds)
        if max_error_length <= 0:
            raise ValueError("max_error_length must be greater than zero.")

        self._database = database
        self._base_delay_seconds = float(base_delay_seconds)
        self._max_delay_seconds = float(max_delay_seconds)
        self._max_error_length = max_error_length

    def mark_succeeded(self, job_id: uuid.UUID, claim_token: uuid.UUID) -> bool:
        """Mark a claimed job as succeeded; returns False if the claim is no longer valid."""
        with self._database.connection() as connection:
            return mark_indexing_job_succeeded(
                connection,
                job_id=job_id,
                claim_token=claim_token,
            )

    def mark_succeeded_with_result(
        self,
        job_id: uuid.UUID,
        claim_token: uuid.UUID,
        result: Mapping[str, Any],
    ) -> bool:
        """Mark a claimed job as succeeded with a JSONB result payload."""
        with self._database.connection() as connection:
            return mark_indexing_job_succeeded_with_result(
                connection,
                job_id=job_id,
                claim_token=claim_token,
                result=result,
            )

    def mark_failed(
        self,
        job_id: uuid.UUID,
        claim_token: uuid.UUID,
        error_message: str | None = None,
    ) -> bool:
        """Mark a claimed job as failed; returns False if the claim is no longer valid."""
        with self._database.connection() as connection:
            return mark_indexing_job_failed(
                connection,
                job_id=job_id,
                claim_token=claim_token,
                error_message=error_message,
                max_error_length=self._max_error_length,
            )

    def record_failure(
        self,
        job_id: uuid.UUID,
        claim_token: uuid.UUID,
        error_message: str | None = None,
        *,
        retryable: bool = True,
    ) -> JobFailureResult | None:
        """Record a processing failure, transitioning to retry_wait or failed."""
        with self._database.connection() as connection:
            return record_indexing_job_failure(
                connection,
                job_id=job_id,
                claim_token=claim_token,
                error_message=error_message,
                retryable=retryable,
                base_delay_seconds=self._base_delay_seconds,
                max_delay_seconds=self._max_delay_seconds,
                max_error_length=self._max_error_length,
            )
