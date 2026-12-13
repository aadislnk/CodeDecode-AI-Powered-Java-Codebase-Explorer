import logging
from threading import Event
from typing import Any

import psycopg
from psycopg import Connection, sql

from app.config import settings

LOGGER = logging.getLogger(__name__)


class JobNotificationListener:
    """Waits for job wake-up notifications on a dedicated PostgreSQL connection."""

    def __init__(
        self,
        database_url: str | None = None,
        *,
        channel: str = settings.INDEXING_JOB_NOTIFICATION_CHANNEL,
        reconnect_delay: float = settings.DATABASE_LISTENER_RECONNECT_DELAY_SECONDS,
        wait_interval: float = settings.DATABASE_LISTENER_WAIT_SECONDS,
    ) -> None:
        self._conninfo = (database_url if database_url is not None else settings.DATABASE_URL).strip()
        if not self._conninfo:
            raise ValueError("DATABASE_URL must be set before starting the notification listener.")
        if not channel.strip():
            raise ValueError("The PostgreSQL notification channel must not be empty.")
        if reconnect_delay <= 0 or wait_interval <= 0:
            raise ValueError("Listener timing values must be greater than zero.")

        self._channel = channel
        self._reconnect_delay = reconnect_delay
        self._wait_interval = wait_interval

    def listen(self, wakeup_event: Event, stop_event: Event) -> None:
        """Set the wake-up event for every notification; job data remains in PostgreSQL."""
        while not stop_event.is_set():
            connection: Connection[Any] | None = None
            try:
                connection = psycopg.connect(
                    self._conninfo,
                    autocommit=True,
                    connect_timeout=settings.DATABASE_CONNECT_TIMEOUT_SECONDS,
                )
                connection.execute(
                    sql.SQL("LISTEN {}").format(sql.Identifier(self._channel))
                )
                LOGGER.info("Listening for PostgreSQL notifications on channel %s.", self._channel)

                while not stop_event.is_set():
                    for _ in connection.notifies(
                        timeout=self._wait_interval,
                        stop_after=1,
                    ):
                        if not stop_event.is_set():
                            wakeup_event.set()
                    if connection.closed:
                        raise psycopg.OperationalError(
                            "The PostgreSQL notification connection closed unexpectedly."
                        )
            except psycopg.Error:
                if not stop_event.is_set():
                    LOGGER.exception(
                        "PostgreSQL notification connection failed; reconnecting in %.1f seconds.",
                        self._reconnect_delay,
                    )
            finally:
                if connection is not None:
                    try:
                        connection.close()
                    except psycopg.Error:
                        LOGGER.exception("Failed to close the PostgreSQL notification connection.")

            if not stop_event.is_set():
                stop_event.wait(self._reconnect_delay)
