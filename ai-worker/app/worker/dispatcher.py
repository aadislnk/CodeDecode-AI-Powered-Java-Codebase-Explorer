import logging
from collections.abc import Mapping

import psycopg
from psycopg_pool import PoolTimeout

from app.database import ClaimedIndexingJob, JobLeaseManager, JobLifecycleUpdater
from app.worker.poller import JobHandler

LOGGER = logging.getLogger(__name__)


class JobDispatcher:
    """Routes claimed jobs by job_type to independent processors without duplicating lifecycle."""

    def __init__(
        self,
        handlers: Mapping[str, JobHandler],
        *,
        lifecycle_updater: JobLifecycleUpdater,
        lease_manager: JobLeaseManager | None = None,
    ) -> None:
        normalized_handlers: dict[str, JobHandler] = {}
        for job_type, handler in handlers.items():
            key = job_type.strip()
            if not key:
                raise ValueError("Registered job_type must not be blank.")
            normalized_handlers[key] = handler

        self._handlers = normalized_handlers
        self._lifecycle = lifecycle_updater
        self._lease_manager = lease_manager

    @property
    def supported_job_types(self) -> tuple[str, ...]:
        """Return the tuple of registered job types."""
        return tuple(self._handlers)

    def __call__(self, job: ClaimedIndexingJob) -> None:
        """Allow the dispatcher to be passed directly as JobPoller's handler."""
        self.dispatch(job)

    def dispatch(self, job: ClaimedIndexingJob) -> None:
        """Route job to its registered processor with lease heartbeat renewal."""
        handler = self._handlers.get(job.job_type)
        if handler is None:
            self._fail_unsupported_job(job)
            return

        if self._lease_manager is None:
            handler(job)
            return

        with self._lease_manager.heartbeat(job.id, job.claim_token):
            handler(job)

    def _fail_unsupported_job(self, job: ClaimedIndexingJob) -> None:
        message = f"Unsupported indexing job type: {job.job_type}."
        LOGGER.warning("Rejecting job %s: %s", job.id, message)
        try:
            outcome = self._lifecycle.record_failure(
                job.id,
                job.claim_token,
                message,
                retryable=False,
            )
            if outcome is None:
                LOGGER.warning(
                    "Skipped failing unsupported job %s because claim token %s is invalid.",
                    job.id,
                    job.claim_token,
                )
        except (PoolTimeout, psycopg.Error):
            LOGGER.exception("Failed to record unsupported job type failure for %s.", job.id)
