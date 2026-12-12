"""Inspect global index storage and evict inactive, regenerable databases."""

import json
import os
import re
import sqlite3
import stat
import time
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from synapse.core.index import SCHEMA_VERSION
from synapse.core.watch.state import pid_is_running, read_watch_status
from synapse.core.watch.supervisor import WatchAlreadyRunning, WatchLock
from synapse.core.workspace import (
    DEFAULT_DB_NAME,
    atomic_write_text,
    data_dir_path,
    data_root,
    read_metadata_file,
    workspace_id,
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
    last_used_ns: int = 0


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
        used = marker.st_mtime_ns if marker else max(db.st_mtime_ns, info.st_mtime_ns)
        age = max(0, int((time.time() - used / 1e9) // _DAY))
        for filename in ("watch.lock", "watch-handoff.lock", "watch.reclaim", "watch.json"):
            _regular(directory / filename)
        watch = read_watch_status(root)
        if watch.running and pid_is_running(watch.pid):
            return CacheEntry(directory.name, path, size, age, "active")
        try:
            if not stat.S_ISDIR(root.stat().st_mode):
                raise ValueError("Workspace path is no longer a directory")
        except FileNotFoundError:
            return CacheEntry(directory.name, path, size, age, "missing", age >= missing_days, used)
        return CacheEntry(directory.name, path, size, age, "present", age >= unused_days, used)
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


@dataclass(frozen=True, slots=True)
class CachePolicy:
    enabled: bool = False
    max_gb: int = 5
    unused_days: int = 30
    missing_days: int = 7

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool or any(
            type(n) is not int or n < 1 for n in (self.max_gb, self.unused_days, self.missing_days)
        ):
            raise ValueError("Cache limits must be positive whole numbers")

    def save(self) -> None:
        atomic_write_text(data_root() / "cache-policy.json", json.dumps(asdict(self)) + "\n")


def cache_policy() -> CachePolicy | None:
    """Only a complete, explicitly enabled policy can authorize background deletion."""
    path = data_root() / "cache-policy.json"
    try:
        if _regular(path):
            values = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(values, dict) and values.keys() == asdict(CachePolicy()).keys():
                return CachePolicy(**values)
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return None


def plan_eviction(
    entries: list[CacheEntry], *, max_bytes: int | None, protected: str | None = None
) -> list[CacheEntry]:
    """Apply retention first, then LRU. Preserve a full day of use and missing-root grace."""
    if max_bytes is not None and max_bytes < 1:
        raise ValueError("The cache limit must be positive")
    plan = [replace(e, eligible=False) if e.workspace_id == protected else e for e in entries]
    if max_bytes is None:
        return plan
    excess = sum(e.size_bytes for e in plan if not e.eligible) - max_bytes
    for i in sorted(range(len(plan)), key=lambda i: plan[i].last_used_ns):
        if excess <= 0:
            break
        entry = plan[i]
        if (
            entry.eligible
            or entry.workspace_id == protected
            or entry.state != "present"
            or not entry.age_days
        ):
            continue
        plan[i] = replace(entry, eligible=True)
        excess -= entry.size_bytes
    return plan


def collect_cache(root: Path) -> None:
    """Run at most one global pass per day, including across simultaneous MCP sessions."""
    policy = cache_policy()
    if not policy or not policy.enabled:
        return
    stamp = data_root() / "cache-last-run.json"
    with WatchLock.for_maintenance("cache-gc"):
        previous = _regular(stamp)
        if previous and 0 <= time.time() - previous.st_mtime < _DAY:
            return
        entries = list_indexes(unused_days=policy.unused_days, missing_days=policy.missing_days)
        total = sum(e.size_bytes for e in entries)
        removed = 0
        count = 0
        for entry in plan_eviction(
            entries, max_bytes=policy.max_gb * 10**9, protected=workspace_id(root)
        ):
            if not entry.eligible:
                continue
            if cache_policy() != policy:
                return
            if prune_index(entry, unused_days=1, missing_days=policy.missing_days):
                count += 1
                removed += entry.size_bytes
        summary = dict(removed_indexes=count, removed_bytes=removed, total_bytes_before=total)
        atomic_write_text(stamp, json.dumps(summary) + "\n")
