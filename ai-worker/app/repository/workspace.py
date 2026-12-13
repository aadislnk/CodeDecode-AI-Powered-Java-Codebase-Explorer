import logging
import os
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.config import settings

LOGGER = logging.getLogger(__name__)

_WORKSPACE_PREFIX = "job-"


class WorkspaceError(RuntimeError):
    """Base error raised for workspace management failures."""


class InvalidWorkspacePathError(WorkspaceError):
    """Raised when a workspace root or job path fails containment validation."""


class WorkspaceCleanupError(WorkspaceError):
    """Raised when a workspace directory cannot be removed safely."""


@dataclass(frozen=True, slots=True)
class JobWorkspace:
    """Isolated filesystem paths allocated for a single indexing job."""

    job_id: uuid.UUID
    workspace_dir: Path
    repository_dir: Path


def _parse_job_id(job_id: uuid.UUID | str) -> uuid.UUID:
    if isinstance(job_id, uuid.UUID):
        return job_id
    try:
        return uuid.UUID(str(job_id).strip())
    except (ValueError, TypeError) as exc:
        raise InvalidWorkspacePathError("job_id must be a valid UUID.") from exc


def _validate_workspace_root(workspace_root: Path | str) -> Path:
    raw = str(workspace_root).strip()
    if not raw:
        raise InvalidWorkspacePathError("workspace_root must not be blank.")
    root_path = Path(raw).resolve(strict=False)
    if root_path.parent == root_path:
        raise InvalidWorkspacePathError(
            f"workspace_root cannot be a filesystem root directory: {root_path}"
        )
    if root_path.is_symlink():
        raise InvalidWorkspacePathError(
            f"workspace_root cannot be a symbolic link: {root_path}"
        )
    return root_path


def _make_writable(path: Path) -> None:
    try:
        current_mode = os.lstat(path).st_mode
        os.chmod(path, current_mode | stat.S_IWUSR)
    except OSError:
        pass


def _unlink_non_following(path: Path) -> None:
    try:
        os.unlink(path)
    except FileNotFoundError:
        return
    except PermissionError:
        _make_writable(path)
        os.unlink(path)


def _rmdir_writable(path: Path) -> None:
    try:
        os.rmdir(path)
    except FileNotFoundError:
        return
    except PermissionError:
        _make_writable(path)
        os.rmdir(path)


def _remove_tree_no_follow(target: Path) -> None:
    """Recursively delete target without following symbolic links."""
    try:
        target_stat = os.lstat(target)
    except FileNotFoundError:
        return

    if stat.S_ISLNK(target_stat.st_mode) or not stat.S_ISDIR(target_stat.st_mode):
        _unlink_non_following(target)
        return

    try:
        with os.scandir(target) as entries:
            for entry in entries:
                entry_path = Path(entry.path)
                if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                    _unlink_non_following(entry_path)
                else:
                    _remove_tree_no_follow(entry_path)
    except FileNotFoundError:
        return
    except PermissionError:
        _make_writable(target)
        with os.scandir(target) as entries:
            for entry in entries:
                entry_path = Path(entry.path)
                if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                    _unlink_non_following(entry_path)
                else:
                    _remove_tree_no_follow(entry_path)

    _rmdir_writable(target)


class WorkspaceManager:
    """Manages isolated temporary workspaces per indexing job under a configured root."""

    def __init__(self, workspace_root: Path | str = settings.WORKER_WORKSPACE_DIR) -> None:
        self._root_dir = _validate_workspace_root(workspace_root)

    @property
    def root_dir(self) -> Path:
        """Return the resolved root directory containing all job workspaces."""
        return self._root_dir

    def get_workspace(self, job_id: uuid.UUID | str) -> JobWorkspace:
        """Compute and validate the isolated workspace paths for job_id without creating them."""
        parsed_id = _parse_job_id(job_id)
        workspace_dir = self._resolve_job_dir(parsed_id)
        repository_dir = (workspace_dir / "repo").resolve(strict=False)
        if not repository_dir.is_relative_to(workspace_dir) or repository_dir.parent != workspace_dir:
            raise InvalidWorkspacePathError("Resolved repository_dir escapes workspace_dir.")
        return JobWorkspace(
            job_id=parsed_id,
            workspace_dir=workspace_dir,
            repository_dir=repository_dir,
        )

    def create_workspace(
        self,
        job_id: uuid.UUID | str,
        *,
        clean_existing: bool = True,
    ) -> JobWorkspace:
        """Create an isolated workspace directory for job_id."""
        workspace = self.get_workspace(job_id)
        self._root_dir.mkdir(parents=True, exist_ok=True)
        if clean_existing and workspace.workspace_dir.exists():
            self.cleanup_workspace(workspace.job_id)
        workspace.workspace_dir.mkdir(parents=True, exist_ok=True)
        return workspace

    def cleanup_workspace(
        self,
        job_id: uuid.UUID | str,
        *,
        ignore_errors: bool = False,
    ) -> bool:
        """Safely delete the workspace for job_id; returns False if already absent."""
        parsed_id = _parse_job_id(job_id)
        workspace_dir = self._resolve_job_dir(parsed_id)
        return self._cleanup_resolved_dir(workspace_dir, ignore_errors=ignore_errors)

    def cleanup_path(
        self,
        workspace_path: Path | str,
        *,
        ignore_errors: bool = False,
    ) -> bool:
        """Safely delete a workspace path after verifying it is a direct child of root_dir."""
        candidate = Path(workspace_path)
        if candidate.is_symlink():
            if candidate.parent.resolve(strict=False) != self._root_dir:
                raise InvalidWorkspacePathError(
                    f"Refusing to remove symlink outside workspace root: {candidate}"
                )
            return self._cleanup_resolved_dir(candidate, ignore_errors=ignore_errors)

        resolved = candidate.resolve(strict=False)
        self._assert_direct_child_workspace(resolved)
        return self._cleanup_resolved_dir(resolved, ignore_errors=ignore_errors)

    def _resolve_job_dir(self, job_id: uuid.UUID) -> Path:
        candidate = (self._root_dir / f"{_WORKSPACE_PREFIX}{job_id}").resolve(strict=False)
        self._assert_direct_child_workspace(candidate)
        return candidate

    def _assert_direct_child_workspace(self, candidate: Path) -> None:
        if (
            candidate == self._root_dir
            or not candidate.is_relative_to(self._root_dir)
            or candidate.parent != self._root_dir
            or not candidate.name.startswith(_WORKSPACE_PREFIX)
        ):
            raise InvalidWorkspacePathError(
                f"Workspace path escapes configured root {self._root_dir}: {candidate}"
            )

    def _cleanup_resolved_dir(self, target: Path, *, ignore_errors: bool) -> bool:
        try:
            os.lstat(target)
        except FileNotFoundError:
            return False

        try:
            _remove_tree_no_follow(target)
            return True
        except OSError as exc:
            LOGGER.exception("Failed to clean up workspace directory %s.", target)
            if ignore_errors:
                return False
            raise WorkspaceCleanupError(
                f"Failed to clean up workspace directory {target}: {exc}"
            ) from exc
