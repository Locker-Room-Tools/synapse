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
    shared_watch_enabled,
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
    snapshot: str = ""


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


# Only generated, immutable branch databases may be evicted independently.
BRANCH_FILE = re.compile(
    r"branch-([0-9a-f]{16})-([0-9a-f]{40}|[0-9a-f]{64})-([0-9a-f]{64})-([0-9a-f]{64})\.sqlite"
)


def _snapshot_entry(path: Path, unused_days: int, missing_days: int) -> CacheEntry | None:
    directory = path.parent
    if not BRANCH_FILE.fullmatch(path.name) or directory.is_symlink() or directory.is_junction():
        return None
    try:
        info = _regular(path)
        if not info or not _regular(directory / "metadata.json"):
            return None
        metadata = read_metadata_file(directory / "metadata.json")
        if not metadata or metadata.workspace_id != directory.name:
            return None
        root = Path(metadata.path)
        if not root.is_absolute() or data_dir_path(root) != directory:
            return None
        age = max(0, int((time.time() - info.st_mtime) // _DAY))
        try:
            root.stat()
            state, retention = "snapshot", unused_days
        except FileNotFoundError:
            state, retention = "missing", missing_days
        return CacheEntry(
            directory.name,
            metadata.path,
            info.st_size,
            age,
            state,
            age >= retention,
            info.st_mtime_ns,
            path.name,
        )
    except (OSError, ValueError, TypeError, RuntimeError, KeyError, AttributeError, OverflowError):
        return None


def _discard_snapshot(entry: CacheEntry) -> bool:
    if not BRANCH_FILE.fullmatch(entry.snapshot) or not re.fullmatch(
        "[0-9a-f]{64}", entry.workspace_id
    ):
        return False
    path = workspaces_dir() / entry.workspace_id / entry.snapshot
    if path.parent.parent.is_symlink() or path.parent.parent.is_junction():
        return False
    current = _snapshot_entry(path, 1, 1)
    if current is None or replace(current, eligible=entry.eligible) != entry:
        return False
    before = _regular(path)
    with path.open("rb") as stream:
        if (
            not before
            or not os.path.samestat(before, os.fstat(stream.fileno()))
            or stream.read(16) != b"SQLite format 3\x00"
        ):
            return False
    if not os.path.samestat(before, path.lstat()):
        return False
    path.unlink()
    return True


def reject_snapshot(path: Path, original: os.stat_result) -> None:
    """Retire a failed verification only if the cache file is still the same copy."""
    with WatchLock.for_maintenance("cache-gc"):
        entry = _snapshot_entry(path, 1, 1)
        if (
            entry
            and entry.last_used_ns == original.st_mtime_ns
            and os.path.samestat(original, path.lstat())
        ):
            _discard_snapshot(entry)


def admit_snapshot(root: Path, staged: Path, destination: Path) -> bool:
    """Bound replaceable copies, never evict a workspace index to make space."""
    if destination.parent != data_dir_path(root) or not BRANCH_FILE.fullmatch(destination.name):
        return False
    if any(
        p.is_symlink() or p.is_junction() for p in (destination.parent, destination.parent.parent)
    ):
        return False
    if destination.exists() or destination.is_symlink() or not _regular(staged):
        return False
    with WatchLock.for_maintenance("cache-gc"):
        policy = cache_policy() or CachePolicy()
        entries = list_indexes(missing_days=policy.missing_days)
        copies = sorted(
            (e for e in entries if e.snapshot and (e.state == "snapshot" or e.eligible)),
            key=lambda e: e.last_used_ns,
        )
        size = staged.stat().st_size
        total = sum(e.size_bytes for e in entries) + size
        limit = policy.max_gb * 10**9
        if total - sum(e.size_bytes for e in copies) > limit:
            return False
        local = [e for e in copies if e.workspace_id == destination.parent.name]
        for victim in local[:-1]:
            if not _discard_snapshot(victim):
                return False
            total -= victim.size_bytes
            copies.remove(victim)
        for victim in copies:
            if total <= limit:
                break
            if _discard_snapshot(victim):
                total -= victim.size_bytes
        if total > limit:
            return False
        os.replace(staged, destination)
        return True


def list_indexes(*, unused_days: int = 30, missing_days: int = 7) -> list[CacheEntry]:
    """Inventory SQLite files without opening databases or creating workspace state."""
    if min(unused_days, missing_days) < 1:
        raise ValueError("Retention must be at least one day")
    parent = workspaces_dir()
    if parent.is_symlink() or parent.is_junction():
        raise ValueError("Refusing to follow a linked workspace store")
    if not parent.exists():
        return []
    entries: list[CacheEntry] = []
    for directory in parent.iterdir():
        if not re.fullmatch("[0-9a-f]{64}", directory.name):
            continue
        if entry := _entry(directory, unused_days, missing_days):
            entries.append(entry)
        if directory.is_symlink() or directory.is_junction() or not directory.is_dir():
            continue
        for path in directory.glob("branch-*.sqlite"):
            if snapshot := _snapshot_entry(path, unused_days, missing_days):
                entries.append(snapshot)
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
        if entry.snapshot:
            return _discard_snapshot(entry)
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
    plan = [
        replace(e, eligible=False) if e.workspace_id == protected and not e.snapshot else e
        for e in entries
    ]
    if max_bytes is None:
        return plan
    excess = sum(e.size_bytes for e in plan if not e.eligible) - max_bytes
    for i in sorted(range(len(plan)), key=lambda i: (not plan[i].snapshot, plan[i].last_used_ns)):
        if excess <= 0:
            break
        entry = plan[i]
        if (
            entry.eligible
            or (not entry.snapshot and entry.workspace_id == protected)
            or entry.state not in ("present", "snapshot")
            or (not entry.snapshot and not entry.age_days)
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
    stamp = data_root() / (
        "shared-cache-last-run.json" if shared_watch_enabled() else "cache-last-run.json"
    )
    with WatchLock.for_maintenance("cache-gc"):
        previous = _regular(stamp)
        # Filesystem timestamps can be slightly ahead of the process clock.
        if previous and abs(time.time() - previous.st_mtime) < _DAY:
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
