# CodeDecode AI Worker

The AI worker is a Python background-processing application. It does not expose
an HTTP API; Spring Boot remains the only API application.

## Requirements

- Python 3.12 or newer (Python 3.12 is the recommended baseline)
- `venv` and `pip`

## Set up the environment

From this directory, create and activate a virtual environment:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

On macOS or Linux:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

From the repository root, copy `.env.example` to `.env` and set values for the
local environment. The worker loads this shared file with `python-dotenv`.
`ai-worker/.env.example` documents worker-specific fallback values; the shared
root file takes precedence when it defines the same setting. Do not commit
`.env` files.

## PostgreSQL connection

Set `DATABASE_URL` in the repository-root `.env` (or the worker `.env` fallback).
The `Database` utility opens a psycopg connection pool for the worker lifetime.
Use `Database.connection()` as a context manager for database work; successful
contexts commit, exceptions roll back, and connections return to the pool.
Close the `Database` instance during worker shutdown, or use it as a context
manager to ensure the pool is closed.

## Indexing-job notifications

`JobNotificationListener` uses a separate, persistent psycopg connection to
`LISTEN` on `codedecode_indexing_jobs`; it does not borrow from the connection
pool. Run `listen(wakeup_event, stop_event)` on a dedicated worker thread. Each
notification sets the wake-up event, while its payload is ignored. The listener
reconnects after PostgreSQL errors and closes its connection when stopped.
Notifications are hints only: job state and work data must be read from
`indexing_jobs`.

## Architecture

The worker polls and processes `repository_index`, `question_answer`, and
`semantic_search` jobs stored in PostgreSQL (`indexing_jobs`). Spring Boot and
the worker coordinate through PostgreSQL and `LISTEN/NOTIFY`
(`codedecode_indexing_jobs`), without a Python HTTP API or external broker.

## Running the Worker

1. Start PostgreSQL (e.g., via Docker Compose in `infrastructure/`).
2. Start the Spring Boot backend (which applies Flyway migrations `V1`–`V6`).
3. From the `ai-worker` directory with `.venv` activated, start the worker:

```sh
python -m app.main
```

On Windows PowerShell without activating `.venv`:

```powershell
.\.venv\Scripts\python.exe -m app.main
```

Send `SIGINT` (`Ctrl+C`) or `SIGTERM` for graceful shutdown: the worker stops
claiming new jobs, allows the active job to finish, closes the listener thread,
and closes the PostgreSQL connection pool.
