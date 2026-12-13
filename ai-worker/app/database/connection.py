import logging
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from typing import Any

import psycopg
from psycopg import Connection
from psycopg_pool import ConnectionPool, PoolTimeout

from app.config import settings

LOGGER = logging.getLogger(__name__)


class Database:
    """Owns the worker's PostgreSQL connection pool and its lifecycle."""

    def __init__(
        self,
        database_url: str | None = None,
        *,
        min_size: int = settings.DATABASE_POOL_MIN_SIZE,
        max_size: int = settings.DATABASE_POOL_MAX_SIZE,
        pool_timeout: float = settings.DATABASE_POOL_TIMEOUT_SECONDS,
        connect_timeout: int = settings.DATABASE_CONNECT_TIMEOUT_SECONDS,
    ) -> None:
        conninfo = (database_url if database_url is not None else settings.DATABASE_URL).strip()
        if not conninfo:
            raise ValueError("DATABASE_URL must be set before opening the database.")
        if min_size < 1 or max_size < min_size:
            raise ValueError("Database pool sizes must satisfy 1 <= min_size <= max_size.")
        if pool_timeout <= 0 or connect_timeout <= 0:
            raise ValueError("Database connection timeouts must be greater than zero.")

        self._pool_timeout = pool_timeout
        self._state_lock = Lock()
        self._closed = False
        self._pool = ConnectionPool(
            conninfo=conninfo,
            min_size=min_size,
            max_size=max_size,
            timeout=pool_timeout,
            kwargs={"connect_timeout": connect_timeout},
            open=False,
            name="codedecode-ai-worker",
        )
        try:
            self._pool.open(wait=True, timeout=pool_timeout)
        except (PoolTimeout, psycopg.Error):
            LOGGER.exception("Unable to initialize the PostgreSQL connection pool.")
            self._pool.close()
            raise

    @contextmanager
    def connection(self) -> Iterator[Connection[Any]]:
        """Check out a connection; the pool commits or rolls back on context exit."""
        with self._state_lock:
            if self._closed:
                raise RuntimeError("The database connection pool is closed.")

        try:
            with self._pool.connection(timeout=self._pool_timeout) as connection:
                yield connection
        except (PoolTimeout, psycopg.Error):
            LOGGER.exception("PostgreSQL connection or query failed.")
            raise

    def close(self) -> None:
        """Close the pool after the worker has stopped using database connections."""
        with self._state_lock:
            if self._closed:
                return
            self._pool.close()
            self._closed = True

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        self.close()
