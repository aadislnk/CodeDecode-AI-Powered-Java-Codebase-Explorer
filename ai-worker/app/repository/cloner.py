import os
import re
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.config import settings
from app.database.connection import Database
from app.database.repositories import RepositoryRecord, RepositoryStore

_CANONICAL_GITHUB_CLONE_URL_RE = re.compile(
    r"^https://github\.com/[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?/[a-z0-9._-]{1,100}\.git$"
)
_URL_CREDENTIALS_RE = re.compile(r"(https?://)([^/@\s]+)@")
_MAX_ERROR_OUTPUT_CHARS = 1000


class GitCloneError(RuntimeError):
    """Base error raised when cloning a repository fails."""


class RepositoryNotFoundError(GitCloneError):
    """Raised when the target repository record does not exist in PostgreSQL."""


class GitNotInstalledError(GitCloneError):
    """Raised when the git executable is not available."""


class GitCloneTimeoutError(GitCloneError):
    """Raised when git clone exceeds the configured timeout."""


class GitCloneFailedError(GitCloneError):
    """Raised when git clone exits unsuccessfully or produces an invalid repository."""


@dataclass(frozen=True, slots=True)
class CloneResult:
    """Result metadata for a completed repository clone."""

    repository_id: uuid.UUID
    full_name: str
    clone_url: str
    branch: str | None
    destination: Path
    revision: str


def _sanitize_git_output(output: str | None) -> str:
    if not output:
        return ""
    sanitized = _URL_CREDENTIALS_RE.sub(r"\1***@", output.strip())
    if len(sanitized) <= _MAX_ERROR_OUTPUT_CHARS:
        return sanitized
    return f"{sanitized[: _MAX_ERROR_OUTPUT_CHARS - 3]}..."


def _validate_clone_url(clone_url: str) -> str:
    normalized = clone_url.strip()
    if not _CANONICAL_GITHUB_CLONE_URL_RE.match(normalized):
        raise GitCloneFailedError("Repository clone_url is not a canonical public GitHub HTTPS URL.")
    return normalized


def _validate_branch_name(branch: str | None) -> str | None:
    if branch is None:
        return None
    normalized = branch.strip()
    if not normalized:
        return None
    if normalized.startswith("-") or any(ch.isspace() for ch in normalized):
        raise GitCloneFailedError("Repository default_branch is invalid.")
    return normalized


def _prepare_destination(destination: Path | str) -> Path:
    dest_path = Path(destination).resolve()
    if dest_path.exists():
        if not dest_path.is_dir():
            raise GitCloneFailedError(f"Clone destination is not a directory: {dest_path}")
        if any(dest_path.iterdir()):
            raise GitCloneFailedError(f"Clone destination directory is not empty: {dest_path}")
    else:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
    return dest_path


def _build_git_env() -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    return env


def clone_public_github_repository(
    record: RepositoryRecord,
    destination: Path | str,
    *,
    timeout_seconds: float = settings.GITHUB_CLONE_TIMEOUT_SECONDS,
    git_executable: str = "git",
) -> CloneResult:
    """Clone a verified public GitHub repository into destination without shell execution."""
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be greater than zero.")
    if not git_executable.strip():
        raise ValueError("git_executable must not be blank.")

    resolved_git = shutil.which(git_executable)
    if resolved_git is None:
        raise GitNotInstalledError(f"Git executable '{git_executable}' was not found on PATH.")

    clone_url = _validate_clone_url(record.clone_url)
    branch = _validate_branch_name(record.default_branch)
    dest_path = _prepare_destination(destination)

    command = [
        resolved_git,
        "clone",
        "--depth",
        "1",
        "--single-branch",
        "--no-tags",
    ]
    if branch is not None:
        command.extend(["--branch", branch])
    command.extend(["--", clone_url, str(dest_path)])

    try:
        completed = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=float(timeout_seconds),
            env=_build_git_env(),
            shell=False,
            check=False,
        )
    except FileNotFoundError as exc:
        raise GitNotInstalledError(f"Git executable '{git_executable}' could not be started.") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitCloneTimeoutError(
            f"Git clone timed out after {timeout_seconds} seconds for {record.full_name}."
        ) from exc
    except OSError as exc:
        raise GitCloneFailedError(f"Failed to execute git clone for {record.full_name}: {exc}") from exc

    if completed.returncode != 0:
        detail = _sanitize_git_output(completed.stderr or completed.stdout)
        message = f"Git clone failed with exit code {completed.returncode} for {record.full_name}."
        if detail:
            message = f"{message} {detail}"
        raise GitCloneFailedError(message)

    if not (dest_path / ".git").is_dir():
        raise GitCloneFailedError(
            f"Git clone completed without creating a valid .git directory at {dest_path}."
        )

    revision = _resolve_head_revision(
        resolved_git,
        dest_path,
        full_name=record.full_name,
        timeout_seconds=timeout_seconds,
    )

    return CloneResult(
        repository_id=record.id,
        full_name=record.full_name,
        clone_url=clone_url,
        branch=branch,
        destination=dest_path,
        revision=revision,
    )


def _resolve_head_revision(
    git_executable: str,
    dest_path: Path,
    *,
    full_name: str,
    timeout_seconds: float,
) -> str:
    try:
        completed = subprocess.run(
            [git_executable, "-C", str(dest_path), "rev-parse", "HEAD"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=min(float(timeout_seconds), 30.0),
            env=_build_git_env(),
            shell=False,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitCloneFailedError(
            f"Failed to resolve HEAD commit revision for {full_name}: {exc}"
        ) from exc

    revision = completed.stdout.strip() if completed.returncode == 0 else ""
    if not revision:
        raise GitCloneFailedError(
            f"Git clone for {full_name} did not produce a valid HEAD commit revision."
        )
    return revision


class RepositoryCloner:
    """Looks up repository metadata in PostgreSQL and clones it safely."""

    def __init__(
        self,
        database: Database,
        *,
        timeout_seconds: float = settings.GITHUB_CLONE_TIMEOUT_SECONDS,
        git_executable: str = "git",
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than zero.")
        if not git_executable.strip():
            raise ValueError("git_executable must not be blank.")

        self._store = RepositoryStore(database)
        self._timeout_seconds = float(timeout_seconds)
        self._git_executable = git_executable

    def clone_repository(self, repository_id: uuid.UUID, destination: Path | str) -> CloneResult:
        """Fetch repository metadata by ID and clone it into destination."""
        record = self._store.get_by_id(repository_id)
        if record is None:
            raise RepositoryNotFoundError(f"Repository {repository_id} was not found.")
        return clone_public_github_repository(
            record,
            destination,
            timeout_seconds=self._timeout_seconds,
            git_executable=self._git_executable,
        )
