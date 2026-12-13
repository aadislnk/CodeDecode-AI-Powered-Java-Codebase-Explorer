import logging
import uuid
from dataclasses import dataclass
from threading import Event, Thread
from typing import Any

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import PoolTimeout

from app.config import settings
from app.database.connection import Database

LOGGER = logging.getLogger(__name__)

_DEFAULT_EXPIRED_LEASE_ERROR = "Worker lease expired before job completion."
_DEFAULT_RECOVERY_BATCH_SIZE = 50

_RENEW_LEASE_SQL = """
UPDATE indexing_jobs
SET lease_expires_at = now() + make_interval(secs => %s),
    updated_at = now()
WHERE id = %s
  AND claim_token = %s
  AND status = 'processing'
RETURNING lease_expires_at;
"""

_RECOVER_EXPIRED_LEASES_SQL = """
WITH expired AS (
    SELECT id
    FROM indexing_jobs
    WHERE status = 'processing'
      AND lease_expires_at IS NOT NULL
      AND lease_expires_at <= now()
    ORDER BY lease_expires_at ASC
    FOR UPDATE SKIP LOCKED
    LIMIT %s
)
UPDATE indexing_jobs AS job
SET status = CASE
        WHEN job.attempt_count < job.max_attempts THEN 'retry_wait'
        ELSE 'failed'
    END,
    available_at = CASE
        WHEN job.attempt_count < job.max_attempts THEN
            now() + make_interval(
                secs => LEAST(
                    %s::double precision,
                    %s::double precision * power(2.0, LEAST(GREATEST(job.attempt_count - 1, 0), 30))
                )
            )
        ELSE job.available_at
    END,
    completed_at = CASE
        WHEN job.attempt_count < job.max_attempts THEN NULL
        ELSE now()
    END,
    last_error = %s,
    claim_token = NULL,
    lease_expires_at = NULL,
    updated_at = now()
FROM expired
WHERE job.id = expired.id
RETURNING job.id, job.status;
"""


@dataclass(frozen=True, slots=True)
class ExpiredLeaseRecoveryResult:
    """Summary of expired processing leases transitioned to retry_wait or failed."""

    recovered_to_retry_count: int
    marked_failed_count: int

    @property
    def total_recovered(self) -> int:
        """Total number of expired jobs recovered in this pass."""
        return self.recovered_to_retry_count + self.marked_failed_count


def renew_indexing_job_lease(
    connection: Connection[Any],
    *,
    job_id: uuid.UUID,
    claim_token: uuid.UUID,
    lease_seconds: float = settings.INDEXING_JOB_LEASE_SECONDS,
) -> bool:
    """Extend lease_expires_at for an actively processing job if claim_token still matches."""
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be greater than zero.")

    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute(
                _RENEW_LEASE_SQL,
                (float(lease_seconds), job_id, claim_token),
            )
            return cursor.fetchone() is not None


def recover_expired_indexing_leases(
    connection: Connection[Any],
    *,
    batch_size: int = _DEFAULT_RECOVERY_BATCH_SIZE,
    base_delay_seconds: float = settings.INDEXING_JOB_RETRY_BASE_DELAY_SECONDS,
    max_delay_seconds: float = settings.INDEXING_JOB_RETRY_MAX_DELAY_SECONDS,
    error_message: str = _DEFAULT_EXPIRED_LEASE_ERROR,
) -> ExpiredLeaseRecoveryResult:
    """Safely transition expired processing jobs using FOR UPDATE SKIP LOCKED."""
    if batch_size <= 0:
        raise ValueError("batch_size must be greater than zero.")
    if base_delay_seconds <= 0 or max_delay_seconds < base_delay_seconds:
        raise ValueError("Invalid retry backoff configuration.")

    with connection.transaction():
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                _RECOVER_EXPIRED_LEASES_SQL,
                (
                    batch_size,
                    float(max_delay_seconds),
                    float(base_delay_seconds),
                    error_message,
                ),
            )
            rows = cursor.fetchall()

    retry_count = sum(1 for row in rows if row["status"] == "retry_wait")
    failed_count = sum(1 for row in rows if row["status"] == "failed")
    return ExpiredLeaseRecoveryResult(
        recovered_to_retry_count=retry_count,
        marked_failed_count=failed_count,
    )


class LeaseHeartbeat:
    """Background heartbeat that renews a claimed job's lease while it is executing."""

    def __init__(
        self,
        lease_manager: "JobLeaseManager",
        *,
        job_id: uuid.UUID,
        claim_token: uuid.UUID,
        renewal_interval_seconds: float,
    ) -> None:
        self._lease_manager = lease_manager
        self._job_id = job_id
        self._claim_token = claim_token
        self._renewal_interval = renewal_interval_seconds
        self._stop_event = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        """Start the daemon heartbeat thread."""
        if self._thread is not None:
            return
        self._thread = Thread(
            target=self._run,
            name=f"lease-heartbeat-{self._job_id}",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the heartbeat thread and wait briefly for it to exit."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _run(self) -> None:
        while not self._stop_event.wait(self._renewal_interval):
            try:
                renewed = self._lease_manager.renew_lease(
                    self._job_id,
                    self._claim_token,
                )
                if not renewed:
                    LOGGER.warning(
                        "Stopping lease renewal for job %s because claim token %s is no longer active.",
                        self._job_id,
                        self._claim_token,
                    )
                    return
            except (PoolTimeout, psycopg.Error):
                LOGGER.exception(
                    "Failed to renew lease for job %s; will retry on next heartbeat.",
                    self._job_id,
                )

    def __enter__(self) -> "LeaseHeartbeat":
        self.start()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.stop()


class JobLeaseManager:
    """Manages active job lease renewal and expired-lease recovery via Database."""

    def __init__(
        self,
        database: Database,
        *,
        lease_seconds: float = settings.INDEXING_JOB_LEASE_SECONDS,
        renewal_interval_seconds: float = settings.INDEXING_JOB_LEASE_RENEWAL_INTERVAL_SECONDS,
        base_delay_seconds: float = settings.INDEXING_JOB_RETRY_BASE_DELAY_SECONDS,
        max_delay_seconds: float = settings.INDEXING_JOB_RETRY_MAX_DELAY_SECONDS,
    ) -> None:
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be greater than zero.")
        if renewal_interval_seconds <= 0 or renewal_interval_seconds >= lease_seconds:
            raise ValueError(
                "renewal_interval_seconds must be greater than 0 and less than lease_seconds."
            )

        self._database = database
        self._lease_seconds = float(lease_seconds)
        self._renewal_interval_seconds = float(renewal_interval_seconds)
        self._base_delay_seconds = float(base_delay_seconds)
        self._max_delay_seconds = float(max_delay_seconds)

    def renew_lease(self, job_id: uuid.UUID, claim_token: uuid.UUID) -> bool:
        """Extend the lease for an active job; returns False if claim is no longer valid."""
        with self._database.connection() as connection:
            return renew_indexing_job_lease(
                connection,
                job_id=job_id,
                claim_token=claim_token,
                lease_seconds=self._lease_seconds,
            )

    def recover_expired_leases(
        self,
        *,
        batch_size: int = _DEFAULT_RECOVERY_BATCH_SIZE,
    ) -> ExpiredLeaseRecoveryResult:
        """Recover expired processing jobs into retry_wait or failed."""
        with self._database.connection() as connection:
            return recover_expired_indexing_leases(
                connection,
                batch_size=batch_size,
                base_delay_seconds=self._base_delay_seconds,
                max_delay_seconds=self._max_delay_seconds,
            )

    def heartbeat(self, job_id: uuid.UUID, claim_token: uuid.UUID) -> LeaseHeartbeat:
        """Create a LeaseHeartbeat context manager for an actively executing job."""
        return LeaseHeartbeat(
            self,
            job_id=job_id,
            claim_token=claim_token,
            renewal_interval_seconds=self._renewal_interval_seconds,
        )
