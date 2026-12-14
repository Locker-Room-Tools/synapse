"""Workspace identity, storage paths, and metadata helpers."""

import errno
import hashlib
import json
import math
import os
import stat
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

DATA_ROOT_ENV_VAR = "SYNAPSE_DATA_DIR"
DEFAULT_DB_NAME = "index.sqlite"
EVENT_RESUME_S = 30


@dataclass(frozen=True, slots=True)
class WorkspaceMetadata:
    """Persisted metadata for one indexed workspace."""

    name: str
    path: str
    workspace_id: str
    created_at: str
    last_indexed_at: str | None
    languages: list[str]


def normalize_workspace_path(path: Path | str) -> Path:
    """Return a normalized absolute workspace path."""
    return Path(path).expanduser().resolve()


def require_workspace_path(path: Path | str) -> Path:
    """Return a normalized workspace path or reject a missing/non-directory path."""
    normalized_path = normalize_workspace_path(path)
    if not normalized_path.is_dir():
        msg = f"Workspace is not a directory: {normalized_path}"
        raise NotADirectoryError(msg)
    return normalized_path


def detect_workspace_root(path: Path | str = ".") -> Path:
    """Return the nearest Git root, falling back to the given directory."""
    candidate = require_workspace_path(path)
    for parent in (candidate, *candidate.parents):
        if (parent / ".git").exists():
            return parent
    return candidate


def workspace_id(path: Path | str) -> str:
    """Return the deterministic workspace identifier for a path."""
    normalized_path = str(normalize_workspace_path(path))
    return hashlib.sha256(normalized_path.encode("utf-8")).hexdigest()


def data_root() -> Path:
    """Return the shared Synapse data directory without creating it."""
    override = os.environ.get(DATA_ROOT_ENV_VAR)
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data).expanduser().resolve() / "synapse"
    return Path.home() / ".local" / "share" / "synapse"


def shared_watch_enabled() -> bool:
    """Older clients must never discover a shared PID in their workspace store."""
    return sys.platform in {"darwin", "linux"} and os.getenv("SYNAPSE_SHARED_WATCH", "1") == "1"


def workspaces_dir() -> Path:
    """Return the index storage root without creating it."""
    return data_root() / ("workspaces-shared-v1" if shared_watch_enabled() else "workspaces")


def data_dir_path(path: Path | str) -> Path:
    """Return the per-workspace data directory path without creating it."""
    return workspaces_dir() / workspace_id(path)


def watch_idle_timeout_s() -> float:
    """Return the automatic watch lifetime without requests. Zero disables expiry."""
    try:
        seconds = float(os.environ.get("SYNAPSE_WATCH_IDLE_HOURS", "24")) * 3600
    except ValueError:
        return 86400
    return seconds if math.isfinite(seconds) and seconds >= 0 else 86400


def touch_cache_file(path: Path) -> None:
    """Refresh a private cache file on platforms with or without no-follow utime."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise OSError("Expected a private cache file")
    if os.utime in os.supports_follow_symlinks:
        os.utime(path, follow_symlinks=False)
    else:
        os.utime(path)


def watch_events_requested() -> bool:
    """Return whether this client opted into native file events."""
    return os.getenv("SYNAPSE_WATCH_EVENTS") == "1"


def _lock_resume_marker(fd: int) -> None:
    deadline = time.monotonic() + 0.3
    while True:
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN) or time.monotonic() >= deadline:
                return
            time.sleep(0.005)


@contextmanager
def record_navigation_use(root: Path) -> Iterator[float | None]:
    """Record native use and hold the marker lock through any resumption wait."""
    marker = data_dir_path(root) / "last-used"
    fd = None
    try:
        try:
            info = marker.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                flags = os.O_RDWR if sys.platform == "win32" else os.O_RDONLY
                fd = os.open(
                    marker, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
                )
        except OSError:
            pass  # The marker can be missing or inaccessible during cache maintenance.
        if fd is not None:
            _lock_resume_marker(fd)
        # Recheck age after locking. Another client may have resumed while we waited.
        yield _record_use(marker)
    finally:
        if fd is not None:
            os.close(fd)


def record_workspace_use(path: Path) -> float | None:
    """Coalesce use and return the time of a native watch resumption hint."""
    return _record_use(data_dir_path(path) / "last-used")


def _record_use(marker: Path) -> float | None:
    try:
        try:
            now = time.time()
            age = now - marker.lstat().st_mtime
        except FileNotFoundError:
            marker.touch(exist_ok=False)
        else:
            timeout = watch_idle_timeout_s()
            events = watch_events_requested()
            interval = 5 if events else 3600
            if age >= (min(interval, timeout / 24) if timeout else interval) or age < 0:
                touch_cache_file(marker)
                if events and age >= EVENT_RESUME_S:
                    return now
    except (OSError, NotImplementedError):
        pass  # Cache bookkeeping must never block navigation.
    return None


def data_dir(path: Path | str) -> Path:
    """Return the per-workspace data directory, creating it when needed."""
    directory = data_dir_path(path)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def db_path(path: Path | str) -> Path:
    """Return the SQLite index path for a workspace."""
    return data_dir(path) / DEFAULT_DB_NAME


def db_file_path(path: Path | str) -> Path:
    """Return the SQLite index path without creating its parent directory."""
    return data_dir_path(path) / DEFAULT_DB_NAME


def metadata_path(path: Path | str) -> Path:
    """Return the metadata JSON path for a workspace."""
    return data_dir(path) / "metadata.json"


def metadata_file_path(path: Path | str) -> Path:
    """Return the metadata JSON path without creating its parent directory."""
    return data_dir_path(path) / "metadata.json"


def logs_dir(path: Path | str) -> Path:
    """Return the logs directory for a workspace, creating it when needed."""
    directory = data_dir(path) / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def watch_state_path(path: Path | str) -> Path:
    """Return the persisted watch status path for a workspace."""
    return data_dir(path) / "watch.json"


def watch_state_file_path(path: Path | str) -> Path:
    """Return the watch status path without creating its parent directory."""
    return data_dir_path(path) / "watch.json"


def watch_lock_path(path: Path | str) -> Path:
    """Return the singleton watch lock path for a workspace."""
    return data_dir(path) / "watch.lock"


def watch_journal_path(path: Path | str) -> Path:
    """Return the watch batch journal path for a workspace."""
    return data_dir(path) / "watch.journal"


def _utc_now() -> str:
    return datetime.now(tz=UTC).isoformat()


def retry_windows_sharing_violation[T](operation: Callable[[], T]) -> T:
    """Allow a concurrent Windows reader or publisher to close its file handle."""
    for delay in (0.01, 0.02, 0.04, 0.08, 0.16):
        try:
            return operation()
        except PermissionError as exc:
            # Python file opens can expose only the CRT errno during replacement.
            if getattr(exc, "winerror", None) not in (5, 32) and not (
                sys.platform == "win32" and exc.errno == errno.EACCES
            ):
                raise
            time.sleep(delay)
    return operation()


def atomic_write_text(path: Path, text: str) -> Path:
    """Write text through a pid-suffixed temporary file and os.replace.

    Newlines are written verbatim so a file's existing line endings survive a rewrite.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        with temporary_path.open("w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        retry_windows_sharing_violation(lambda: os.replace(temporary_path, path))
    finally:
        temporary_path.unlink(missing_ok=True)
    return path


def read_metadata(path: Path | str) -> WorkspaceMetadata | None:
    """Load workspace metadata, treating missing or unreadable metadata as absent.

    Metadata is regenerable state: a corrupt or truncated file must read as "not
    initialized" so the ensure path rewrites it instead of crashing every status,
    ensure, and watch probe that asks whether the workspace is initialized.
    """
    return read_metadata_file(metadata_file_path(path))


def read_metadata_file(file_path: Path) -> WorkspaceMetadata | None:
    """Load metadata when only the data directory is known."""
    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    try:
        return WorkspaceMetadata(
            name=str(payload["name"]),
            path=str(payload["path"]),
            workspace_id=str(payload["workspace_id"]),
            created_at=str(payload["created_at"]),
            last_indexed_at=payload.get("last_indexed_at"),
            languages=sorted(str(language) for language in payload.get("languages", [])),
        )
    except (KeyError, TypeError):
        return None


def write_metadata(
    path: Path | str,
    *,
    last_indexed_at: str | None,
    languages: list[str],
) -> WorkspaceMetadata:
    """Persist workspace metadata and return the stored representation."""
    normalized_path = normalize_workspace_path(path)
    existing = read_metadata(normalized_path)
    metadata = WorkspaceMetadata(
        name=normalized_path.name,
        path=str(normalized_path),
        workspace_id=workspace_id(normalized_path),
        created_at=existing.created_at if existing else _utc_now(),
        last_indexed_at=last_indexed_at,
        languages=sorted(set(languages)),
    )
    atomic_write_text(
        metadata_path(normalized_path),
        json.dumps(asdict(metadata), indent=2, sort_keys=True),
    )
    return metadata
