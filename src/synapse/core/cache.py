"""Inspect global index storage and evict inactive, regenerable databases."""

import os
import re
import sqlite3
import stat
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from synapse.core.index import SCHEMA_VERSION
from synapse.core.watch.state import pid_is_running, read_watch_status
from synapse.core.watch.supervisor import WatchAlreadyRunning, WatchLock
from synapse.core.workspace import (
    DEFAULT_DB_NAME,
    data_dir_path,
    read_metadata_file,
    workspaces_dir,
)

_DAY = 86400
_SIDECARS = ("-wal", "-shm", "-journal")


@dataclass(frozen=True, slots=True)
class CacheEntry:
    workspace_id: str
    path: str | None
    size_bytes: int
    age_days: int | None
    state: str
    eligible: bool = False


def _regular(path: Path) -> os.stat_result | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"Not a private regular file: {path}")
    return info


def _entry(directory: Path, unused_days: int, missing_days: int) -> CacheEntry | None:
    if directory.is_symlink() or directory.is_junction() or not directory.is_dir():
        return None
    database = directory / DEFAULT_DB_NAME
    size = 0
    try:
        db = _regular(database)
        if db is None:
            return None
        size = db.st_size
        for suffix in _SIDECARS:
            if sidecar := _regular(database.with_name(database.name + suffix)):
                size += sidecar.st_size
        info = _regular(directory / "metadata.json")
        metadata = read_metadata_file(directory / "metadata.json") if info else None
        if not info or not metadata or metadata.workspace_id != directory.name:
            raise ValueError("Invalid workspace identity")
        path = metadata.path
        root = Path(path)
        if not root.is_absolute() or data_dir_path(root) != directory:
            raise ValueError("Workspace path changed")
        marker = _regular(directory / "last-used")
        # For older installations the last write is the only available estimate.
        used = marker.st_mtime if marker else max(db.st_mtime, info.st_mtime)
        age = max(0, int((time.time() - used) // _DAY))
        for filename in ("watch.lock", "watch-handoff.lock", "watch.reclaim", "watch.json"):
            _regular(directory / filename)
        watch = read_watch_status(root)
        if watch.running and pid_is_running(watch.pid):
            return CacheEntry(directory.name, path, size, age, "active")
        try:
            if not stat.S_ISDIR(root.stat().st_mode):
                raise ValueError("Workspace path is no longer a directory")
        except FileNotFoundError:
            return CacheEntry(directory.name, path, size, age, "missing", age >= missing_days)
        return CacheEntry(directory.name, path, size, age, "present", age >= unused_days)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RuntimeError):
        return CacheEntry(directory.name, None, size, None, "unverified")


def list_indexes(*, unused_days: int = 30, missing_days: int = 7) -> list[CacheEntry]:
    """Inventory SQLite files without opening databases or creating workspace state."""
    if min(unused_days, missing_days) < 1:
        raise ValueError("Retention must be at least one day")
    parent = workspaces_dir()
    if parent.is_symlink() or parent.is_junction():
        raise ValueError("Refusing to follow a linked workspace store")
    if not parent.exists():
        return []
    entries = [
        entry
        for directory in parent.iterdir()
        if re.fullmatch("[0-9a-f]{64}", directory.name)
        and (entry := _entry(directory, unused_days, missing_days))
    ]
    return sorted(entries, key=lambda e: (-e.size_bytes, e.workspace_id))


def _remove_database(database: Path) -> bool:
    # Let SQLite drain its own WAL. Never unlink sidecars of a live connection.
    with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=0)) as conn:
        if not 0 < conn.execute("PRAGMA user_version").fetchone()[0] <= SCHEMA_VERSION:
            return False
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"files", "symbols", "relations", "index_meta"} <= tables:
            return False
        if conn.execute("PRAGMA journal_mode=delete").fetchone()[0] != "delete":
            return False
        conn.execute("BEGIN EXCLUSIVE")
        if conn.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
            return False
        if any(database.with_name(database.name + s).exists() for s in _SIDECARS):
            return False
        if os.name == "posix":
            database.unlink()
            return True
    # Windows refuses deletion while another connection has an open file handle.
    database.unlink()
    return True


def prune_index(entry: CacheEntry, *, unused_days: int = 30, missing_days: int = 7) -> bool:
    """Revalidate a candidate under the writer lock. Skip busy or changed entries."""
    if (
        not entry.eligible
        or not entry.path
        or not re.fullmatch("[0-9a-f]{64}", entry.workspace_id)
        or min(unused_days, missing_days) < 1
    ):
        return False
    directory = workspaces_dir() / entry.workspace_id
    try:
        if directory.parent.is_symlink() or directory.parent.is_junction():
            return False
        if _entry(directory, unused_days, missing_days) != entry:
            return False
        with WatchLock(entry.path, allow_missing=True):
            if _entry(directory, unused_days, missing_days) != entry:
                return False
            return _remove_database(directory / DEFAULT_DB_NAME)
    except (WatchAlreadyRunning, sqlite3.Error, OSError, ValueError):
        return False
