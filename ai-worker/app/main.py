import logging
import os
import signal
import sys
from types import FrameType

from app.config import settings
from app.database import Database, JobNotificationListener
from app.worker import JobPoller, build_worker_poller

LOGGER = logging.getLogger(__name__)


def _configure_logging() -> None:
    level_name = os.getenv("WORKER_LOG_LEVEL", "INFO").strip().upper() or "INFO"
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s",
    )


def _validate_startup_config() -> None:
    if not settings.DATABASE_URL:
        raise RuntimeError("DATABASE_URL must be configured before starting the AI worker.")
    if settings.INDEXING_JOB_LEASE_RENEWAL_INTERVAL_SECONDS >= settings.INDEXING_JOB_LEASE_SECONDS:
        raise RuntimeError(
            "INDEXING_JOB_LEASE_RENEWAL_INTERVAL_SECONDS must be less than "
            "INDEXING_JOB_LEASE_SECONDS."
        )


def _register_signal_handlers(poller: JobPoller) -> None:
    def _handle_shutdown(signum: int, _frame: FrameType | None) -> None:
        try:
            sig_name = signal.Signals(signum).name
        except ValueError:
            sig_name = str(signum)
        LOGGER.info("Received %s; stopping new job claims and shutting down...", sig_name)
        poller.stop()

    signal.signal(signal.SIGINT, _handle_shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_shutdown)


def main() -> int:
    """Start the CodeDecode Python worker with graceful signal-driven shutdown."""
    _configure_logging()

    try:
        _validate_startup_config()
    except RuntimeError as exc:
        LOGGER.error("Invalid worker startup configuration: %s", exc)
        return 1

    database: Database | None = None
    poller: JobPoller | None = None

    try:
        database = Database()
        listener = JobNotificationListener()
        poller = build_worker_poller(database, listener=listener)
        _register_signal_handlers(poller)
        LOGGER.info("CodeDecode AI worker started.")
        poller.run()
        return 0
    except KeyboardInterrupt:
        LOGGER.info("Worker interrupted; shutting down.")
        if poller is not None:
            poller.stop()
        return 0
    except Exception:
        LOGGER.exception("Fatal error in CodeDecode AI worker.")
        return 1
    finally:
        if poller is not None:
            poller.stop()
        if database is not None:
            database.close()
        LOGGER.info("CodeDecode AI worker stopped.")


if __name__ == "__main__":
    sys.exit(main())
