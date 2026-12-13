import logging
import time
from collections.abc import Callable
from threading import Event, Thread

import psycopg
from psycopg_pool import PoolTimeout

from app.config import settings
from app.database.jobs import ClaimedIndexingJob, JobClaimer
from app.database.leases import JobLeaseManager
from app.database.listener import JobNotificationListener

LOGGER = logging.getLogger(__name__)

JobHandler = Callable[[ClaimedIndexingJob], None]


class JobPoller:
    """Discovers eligible indexing jobs on startup, on wake-up, and on a fixed interval."""

    def __init__(
        self,
        claimer: JobClaimer,
        *,
        listener: JobNotificationListener | None = None,
        lease_manager: JobLeaseManager | None = None,
        on_job_claimed: JobHandler | None = None,
        poll_interval: float = settings.WORKER_POLL_INTERVAL,
        recovery_interval: float = settings.INDEXING_JOB_LEASE_RECOVERY_INTERVAL_SECONDS,
        wakeup_event: Event | None = None,
        stop_event: Event | None = None,
    ) -> None:
        if poll_interval <= 0:
            raise ValueError("poll_interval must be greater than zero.")
        if recovery_interval <= 0:
            raise ValueError("recovery_interval must be greater than zero.")

        self._claimer = claimer
        self._listener = listener
        self._lease_manager = lease_manager
        self._on_job_claimed = on_job_claimed
        self._poll_interval = float(poll_interval)
        self._recovery_interval = float(recovery_interval)
        self._last_recovery_monotonic = 0.0
        self._wakeup_event = wakeup_event if wakeup_event is not None else Event()
        self._stop_event = stop_event if stop_event is not None else Event()
        self._listener_thread: Thread | None = None

    @property
    def wakeup_event(self) -> Event:
        """Return the event used to wake the poller for an immediate poll."""
        return self._wakeup_event

    @property
    def stop_event(self) -> Event:
        """Return the event used to signal poller shutdown."""
        return self._stop_event

    def poll_once(self) -> ClaimedIndexingJob | None:
        """Attempt to claim one eligible indexing job via JobClaimer."""
        return self._claimer.claim_next_job()

    def drain_available_jobs(self) -> int:
        """Claim eligible jobs until none remain or shutdown is requested."""
        claimed_count = 0
        while not self._stop_event.is_set():
            job = self.poll_once()
            if job is None:
                break
            claimed_count += 1
            LOGGER.info(
                "Claimed indexing job %s (type=%s, attempt=%d/%d).",
                job.id,
                job.job_type,
                job.attempt_count,
                job.max_attempts,
            )
            if self._on_job_claimed is not None:
                try:
                    self._on_job_claimed(job)
                except Exception:
                    LOGGER.exception(
                        "Unhandled error while processing claimed indexing job %s.",
                        job.id,
                    )
        return claimed_count

    def run(self) -> None:
        """Run startup recovery and periodic polling until stop() is called."""
        self._start_listener_if_configured()
        LOGGER.info(
            "Starting job poller (poll_interval=%.1fs, worker_id=%s).",
            self._poll_interval,
            self._claimer.worker_id,
        )

        try:
            while not self._stop_event.is_set():
                # Clear before polling so notifications arriving mid-poll trigger another pass.
                self._wakeup_event.clear()

                try:
                    self._recover_expired_leases_if_due()
                    self.drain_available_jobs()
                except (PoolTimeout, psycopg.Error):
                    LOGGER.exception(
                        "Failed to poll indexing jobs; retrying in up to %.1f seconds.",
                        self._poll_interval,
                    )

                if self._stop_event.is_set():
                    break

                self._wakeup_event.wait(timeout=self._poll_interval)
        finally:
            self.stop()
            self._join_listener_thread()

    def stop(self) -> None:
        """Signal the poller and any managed listener thread to stop."""
        self._stop_event.set()
        self._wakeup_event.set()

    def _recover_expired_leases_if_due(self) -> None:
        if self._lease_manager is None:
            return
        now = time.monotonic()
        if self._last_recovery_monotonic > 0.0 and (
            now - self._last_recovery_monotonic < self._recovery_interval
        ):
            return
        self._last_recovery_monotonic = now
        result = self._lease_manager.recover_expired_leases()
        if result.total_recovered > 0:
            LOGGER.warning(
                "Recovered %d expired processing jobs (retry_wait=%d, failed=%d).",
                result.total_recovered,
                result.recovered_to_retry_count,
                result.marked_failed_count,
            )

    def _start_listener_if_configured(self) -> None:
        if self._listener is None or self._listener_thread is not None:
            return
        self._listener_thread = Thread(
            target=self._listener.listen,
            args=(self._wakeup_event, self._stop_event),
            name="codedecode-job-listener",
            daemon=True,
        )
        self._listener_thread.start()

    def _join_listener_thread(self) -> None:
        if self._listener_thread is None:
            return
        self._listener_thread.join(timeout=settings.DATABASE_LISTENER_WAIT_SECONDS + 1.0)
        self._listener_thread = None
