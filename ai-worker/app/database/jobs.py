import os
import socket
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from app.config import settings
from app.database.connection import Database

ELIGIBLE_JOB_STATUSES = ("queued", "retry_wait")

_CLAIM_NEXT_JOB_SQL = """
WITH next_job AS (
    SELECT id
    FROM indexing_jobs
    WHERE status = ANY(%s)
      AND available_at <= now()
      AND attempt_count < max_attempts
    ORDER BY available_at ASC, created_at ASC
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
UPDATE indexing_jobs AS job
SET status = 'processing',
    attempt_count = job.attempt_count + 1,
    claimed_by = %s,
    claim_token = %s,
    lease_expires_at = now() + make_interval(secs => %s),
    started_at = COALESCE(job.started_at, now()),
    updated_at = now()
FROM next_job
WHERE job.id = next_job.id
RETURNING
    job.id,
    job.repository_id,
    job.job_type,
    job.status,
    job.payload,
    job.idempotency_key,
    job.attempt_count,
    job.max_attempts,
    job.available_at,
    job.claimed_by,
    job.claim_token,
    job.lease_expires_at,
    job.last_error,
    job.created_at,
    job.updated_at,
    job.started_at,
    job.completed_at;
"""


@dataclass(frozen=True, slots=True)
class ClaimedIndexingJob:
    """Represents an indexing job atomically claimed by a worker."""

    id: uuid.UUID
    repository_id: uuid.UUID
    job_type: str
    status: str
    payload: dict[str, Any]
    idempotency_key: str | None
    attempt_count: int
    max_attempts: int
    available_at: datetime
    claimed_by: str
    claim_token: uuid.UUID
    lease_expires_at: datetime
    last_error: str | None
    created_at: datetime
    updated_at: datetime
    started_at: datetime
    completed_at: datetime | None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "ClaimedIndexingJob":
        """Map a PostgreSQL dict_row result into a typed ClaimedIndexingJob."""
        return cls(
            id=row["id"],
            repository_id=row["repository_id"],
            job_type=row["job_type"],
            status=row["status"],
            payload=dict(row["payload"] or {}),
            idempotency_key=row["idempotency_key"],
            attempt_count=row["attempt_count"],
            max_attempts=row["max_attempts"],
            available_at=row["available_at"],
            claimed_by=row["claimed_by"],
            claim_token=row["claim_token"],
            lease_expires_at=row["lease_expires_at"],
            last_error=row["last_error"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
        )


def default_worker_id() -> str:
    """Build a stable identifier for the current worker process."""
    return f"{socket.gethostname()}-{os.getpid()}"


def claim_next_indexing_job(
    connection: Connection[Any],
    *,
    worker_id: str | None = None,
    lease_seconds: float = settings.INDEXING_JOB_LEASE_SECONDS,
) -> ClaimedIndexingJob | None:
    """Atomically claim the next eligible indexing job using SKIP LOCKED."""
    resolved_worker_id = (worker_id if worker_id is not None else default_worker_id()).strip()
    if not resolved_worker_id:
        raise ValueError("worker_id must not be blank.")
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be greater than zero.")

    claim_token = uuid.uuid4()

    with connection.transaction():
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                _CLAIM_NEXT_JOB_SQL,
                (
                    list(ELIGIBLE_JOB_STATUSES),
                    resolved_worker_id,
                    claim_token,
                    float(lease_seconds),
                ),
            )
            row = cursor.fetchone()

    if row is None:
        return None
    return ClaimedIndexingJob.from_row(row)


class JobClaimer:
    """Claims eligible indexing jobs from PostgreSQL via the worker connection pool."""

    def __init__(
        self,
        database: Database,
        *,
        worker_id: str | None = None,
        lease_seconds: float = settings.INDEXING_JOB_LEASE_SECONDS,
    ) -> None:
        resolved_worker_id = (worker_id if worker_id is not None else default_worker_id()).strip()
        if not resolved_worker_id:
            raise ValueError("worker_id must not be blank.")
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be greater than zero.")

        self._database = database
        self._worker_id = resolved_worker_id
        self._lease_seconds = float(lease_seconds)

    @property
    def worker_id(self) -> str:
        """Return the identifier recorded in claimed_by for this claimer."""
        return self._worker_id

    def claim_next_job(self) -> ClaimedIndexingJob | None:
        """Claim one eligible indexing job or return None if none is available."""
        with self._database.connection() as connection:
            return claim_next_indexing_job(
                connection,
                worker_id=self._worker_id,
                lease_seconds=self._lease_seconds,
            )
