"""Per-workspace initialization and readiness lifecycle."""

import os
import sqlite3
import stat
from _thread import LockType
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing, suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from threading import Lock
from time import monotonic, sleep
from weakref import WeakValueDictionary

from synapse.core.config import IgnoreWriteResult
from synapse.core.config.ignore_presets import bootstrap_project_ignores
from synapse.core.index import SymbolIndex, index_maintenance_reason
from synapse.core.indexing import (
    REFERENCE_FINGERPRINT_KEY,
    hash_source,
    index_workspace,
    iter_source_entries,
    iter_source_files,
    reference_extraction_fingerprint,
    reference_index_is_stale,
)
from synapse.core.languages import (
    LANGUAGES,
    GrammarNotInstalledError,
    detect_language,
    install_grammars,
    missing_grammars,
    to_treesitter_name,
)
from synapse.core.navigation import OrientRequest, preview_orientation
from synapse.core.provenance import runtime_provenance
from synapse.core.watch.daemon import (
    ensure_watch_daemon,
    reject_newer_writer,
    wait_for_watch_to_stop,
)
from synapse.core.watch.state import (
    pid_is_running,
    read_watch_status,
    watch_status_payload,
    watch_writer_reason,
)
from synapse.core.watch.supervisor import WatchAlreadyRunning, WatchLock, request_watch_stop
from synapse.core.workspace import (
    db_file_path,
    db_path,
    read_metadata,
    record_navigation_use,
    record_workspace_use,
    require_workspace_path,
    watch_events_requested,
)


class WorkspaceState(StrEnum):
    """User-facing workspace lifecycle states."""

    UNINITIALIZED = "uninitialized"
    INITIALIZING = "initializing"
    READY = "ready"
    DEGRADED = "degraded"


class WorkspaceNotReadyError(RuntimeError):
    """Raised when a query is attempted before workspace initialization."""


@dataclass(frozen=True, slots=True)
class EnsureWorkspaceResult:
    """Result of idempotently preparing one workspace."""

    workspace_path: str
    action: str
    initialized: bool
    daemon: dict[str, object]
    index: dict[str, object]
    # Identity of the Synapse serving this call, so a stale globally-installed build
    # is visible rather than mistaken for the checkout under development.
    runtime: dict[str, object]
    # Set only when first-run initialization created a .synapseignore in the repository.
    ignore_bootstrap: dict[str, object] | None = None
    # Set only when this call repaired something, naming the reasons it acted on.
    repair: dict[str, object] | None = None

    def to_payload(self) -> dict[str, object]:
        """Return the MCP/CLI response shape."""
        return asdict(self)


def _workspace_state(
    initialized: bool, running: bool, degraded: bool, needs_reconcile: bool
) -> WorkspaceState:
    if not initialized or (running and needs_reconcile):
        return WorkspaceState.INITIALIZING if running else WorkspaceState.UNINITIALIZED
    if running and not degraded:
        return WorkspaceState.READY
    return WorkspaceState.DEGRADED


def workspace_status_payload(workspace_path: str | Path) -> dict[str, object]:
    """Return read-only initialization and daemon health for a workspace."""
    root = require_workspace_path(workspace_path)
    initialized = read_metadata(root) is not None
    watch = watch_status_payload(root)
    state = _workspace_state(
        initialized,
        bool(watch["running"]),
        bool(watch["degraded"]),
        bool(watch.get("needs_reconcile")),
    )
    return {
        "workspace_path": str(root),
        "state": state.value,
        "initialized": initialized,
        "daemon": watch,
        "runtime": runtime_provenance().to_payload(),
    }


def require_workspace_ready(workspace_path: str | Path) -> Path:
    """Return a ready workspace or direct the agent to the ensure tool."""
    root = require_workspace_path(workspace_path)
    record_workspace_use(root)
    status = workspace_status_payload(root)
    if status["state"] != WorkspaceState.READY:
        watch = status.get("daemon")
        if status["initialized"] and isinstance(watch, dict) and watch.get("needs_reconcile"):
            return ensure_navigation_ready(root)
        msg = (
            f"Synapse workspace is {status['state']}. "
            "Call synapse_ensure_workspace (or a navigation tool, which initializes "
            "automatically) before using query tools."
        )
        raise WorkspaceNotReadyError(msg)
    return root


# A lost repair race is resolved by waiting for the winner's atomic rebuild, not by
# failing: an agent has no way to act on a lock collision it never caused.
NAVIGATION_REPAIR_TIMEOUT_S = 120.0
_NAVIGATION_POLL_INTERVAL_S = 0.2


def navigation_repair_reason(workspace_path: str | Path) -> str | None:
    """Return why a navigation call must repair this workspace, or None when it is ready.

    Readiness for navigation is more than metadata plus daemon health. Schema migration
    runs on any ``SymbolIndex`` construction, so a workspace can report READY while its
    relations were produced under older extraction semantics; serving those forever is
    the failure this check exists to prevent.

    Readiness also covers the two ways orientation can hand back handles that
    inspection cannot resolve: a daemon whose write contract this runtime cannot verify,
    and persisted rows whose handle is missing. Neither is visible to the schema or
    fingerprint checks, so a workspace can otherwise report READY while every rendered
    handle is unresolvable.

    Strictly read-only: it must never create, migrate, or write the index, because it
    runs while a watch daemon or a concurrent rebuild may own the database. Checks are
    ordered cheapest-first, so a healthy workspace pays one stat, one status-file read,
    one grammar listing, and one read-only SQLite snapshot.
    """
    root = require_workspace_path(workspace_path)
    if not db_file_path(root).exists():
        # Metadata can outlive a deleted cache, and the staleness probe reads such a
        # workspace as fresh because it has no stored fingerprint to disagree with.
        return "no-index"
    metadata = read_metadata(root)
    watch = read_watch_status(root)
    state = _workspace_state(
        metadata is not None,
        watch.running and pid_is_running(watch.pid),
        watch.degraded,
        watch.needs_reconcile,
    )
    if state != WorkspaceState.READY:
        return "not-ready"
    if watch_writer_reason(watch) is not None:
        return "stale-writer"
    missing = missing_grammars()
    # The watcher checks new paths asynchronously. An unrelated missing
    # parser should not require a crawl.
    if (
        missing
        and metadata is not None
        and any(
            LANGUAGES[language].tree_sitter_name in missing
            for language in metadata.languages
            if language in LANGUAGES
        )
    ):
        return "missing-grammars"
    return index_maintenance_reason(
        db_file_path(root),
        expected_reference=(REFERENCE_FINGERPRINT_KEY, reference_extraction_fingerprint()),
    )


def _require_navigation_grammars(root: Path) -> None:
    missing = set(missing_grammars())
    if not missing:
        return
    required = {
        to_treesitter_name(language)
        for path in iter_source_files(root)
        if (language := detect_language(path)) is not None
    }
    unavailable = required & missing
    if unavailable:
        msg = (
            f"Missing tree-sitter grammars for this workspace: {', '.join(sorted(unavailable))}. "
            "Run 'synapse grammars install' to install them before navigating."
        )
        raise GrammarNotInstalledError(msg)


def _build_progress(root: Path) -> int:
    """Track writes to the temporary database and WAL during an atomic rebuild."""
    database = db_file_path(root)
    latest = 0
    for path in database.parent.glob(f".{database.stem}.*.tmp*"):
        try:
            latest = max(latest, path.stat().st_mtime_ns)
        except FileNotFoundError:
            continue
    return latest


def _await_concurrent_repair(root: Path) -> bool:
    """Wait out another process's repair, reporting whether the workspace became ready."""
    writer, handoff = WatchLock(root), WatchLock.for_handoff(root)
    progress = _build_progress(root)
    deadline = monotonic() + NAVIGATION_REPAIR_TIMEOUT_S
    owner_missing_since: float | None = None
    while True:
        reason = navigation_repair_reason(root)
        if reason is None:
            return True
        if reason == "stale-writer":
            owner = read_watch_status(root)
            if owner.running and pid_is_running(owner.pid):
                reject_newer_writer(owner)
        # A publisher can release watch.lock just before electing a daemon launcher.
        now = monotonic()
        if writer.has_owner() or handoff.has_owner():
            owner_missing_since = None
        elif owner_missing_since is None:
            owner_missing_since = now
        elif now - owner_missing_since >= 1.0:
            return False
        if now >= deadline:
            updated = _build_progress(root)
            if updated <= progress:
                return False
            progress = updated
            deadline = monotonic() + NAVIGATION_REPAIR_TIMEOUT_S
        sleep(_NAVIGATION_POLL_INTERVAL_S)


# Only an explicit preview starts work in the background. Keep at most one cold
# build per server process, and use the normal watch lock across processes.
_preview_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="synapse-preview")
_preview_lock = Lock()
_preview_builds: dict[Path, Future[Path]] = {}


def _build_preview_index(root: Path) -> Path:
    ready = _ensure_navigation_ready(root)
    # Keep failures for the next caller to observe, release successful builds immediately.
    with _preview_lock:
        del _preview_builds[root]
    return ready


def _join_preview(root: Path, *, wait: bool) -> None:
    with _preview_lock:
        future = _preview_builds.get(root)
    if future is None or (not wait and not future.done()):
        return
    try:
        future.result()
    finally:
        with _preview_lock:
            if _preview_builds.get(root) is future:
                del _preview_builds[root]


def preview_if_cold(root: Path, request: OrientRequest) -> str | None:
    """Optionally return bounded source while a new workspace builds its first index."""
    if os.name != "posix" or not any(term.strip() for term in request.terms):
        return None
    _join_preview(root, wait=False)
    if db_file_path(root).exists() or read_metadata(root) is not None:
        return None
    bootstrap_project_ignores(root)
    result = preview_orientation(root, request)
    with _preview_lock:
        if root not in _preview_builds and not db_file_path(root).exists():
            _preview_builds[root] = _preview_pool.submit(_build_preview_index, root)
    return result


_resume_guard = Lock()
_resume_locks: WeakValueDictionary[Path, LockType] = WeakValueDictionary()


def _record_navigation(root: Path) -> None:
    if not watch_events_requested():
        record_workspace_use(root)
        return
    # Keep concurrent readers behind the request that consumes the idle marker.
    with _resume_guard:
        lock = _resume_locks.setdefault(root, Lock())
    with lock, record_navigation_use(root) as resumed:
        if resumed is not None:
            _wait_for_resume(root, resumed)


def ensure_navigation_ready(workspace_path: str | Path) -> Path:
    """Join a preview build for this workspace, then recheck its readiness."""
    root = require_workspace_path(workspace_path)
    _record_navigation(root)
    _join_preview(root, wait=True)
    return _ensure_navigation_ready(root)


def _small_workspace_unchanged(root: Path) -> bool:
    """Skip waiting only when a small, complete source set matches one snapshot."""
    deadline = monotonic() + 0.015
    remaining = 1 << 20
    try:
        uri = db_file_path(root).as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as conn:
            expected = dict(conn.execute("SELECT path, content_hash FROM files LIMIT 65"))
        if len(expected) > 64:
            return False
        for path, relative, _ in iter_source_entries(root, max_entries=512):
            if relative not in expected or monotonic() >= deadline:
                return False
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_size > remaining:
                return False
            with path.open("rb") as stream:
                source = stream.read(remaining + 1)
            remaining -= len(source)
            if remaining < 0 or hash_source(source) != expected.pop(relative):
                return False
        return not expected and monotonic() < deadline
    except (OSError, OverflowError, ValueError, sqlite3.Error):
        return False


def _wait_for_resume(root: Path, resumed: float) -> None:
    """Give the existing event writer a bounded head start after inactivity."""
    since = datetime.fromtimestamp(resumed, UTC).isoformat()
    deadline = monotonic() + 0.3
    first = True
    while monotonic() < deadline:
        status = read_watch_status(root)
        if (
            not status.running
            or status.degraded
            or status.needs_reconcile
            or status.backend not in ("events", "shared-events")
            or watch_writer_reason(status) is not None
            or (
                status.last_reconcile_started_at
                and status.last_reconcile_started_at >= since
                and status.last_reconcile_finished_at
                and status.last_reconcile_finished_at >= status.last_reconcile_started_at
            )
        ):
            return
        if first and _small_workspace_unchanged(root):
            return
        first = False
        sleep(0.01)


def _ensure_navigation_ready(root: Path) -> Path:
    """Return a workspace that is queryable and current, repairing it only when needed.

    This is the complete readiness decision for the navigation tools, so the MCP layer
    stays a delegator. A healthy, current workspace is never re-ensured and never
    re-indexed. Repair uses local parsers and shares the workspace preparation path
    for stopping the daemon, acquiring the watch lock, and rebuilding the index.

    Another process may be performing exactly that repair. Losing the lock race is not
    an error as long as the workspace is queryable and current afterwards, so the
    reason is probed once more before failing.
    """
    reason = navigation_repair_reason(root)
    if reason is None:
        return root
    try:
        _prepare_workspace(
            root,
            force=reason == "missing-grammars" and read_metadata(root) is not None,
            reindex=reason == "no-index",
            navigation=True,
        )
    except GrammarNotInstalledError as exc:
        raise WorkspaceNotReadyError(str(exc)) from exc
    except sqlite3.OperationalError as exc:
        # A reader can block publication without another writer taking over.
        if navigation_repair_reason(root) is None:
            return root
        msg = f"Synapse index repair failed ({exc}). Retry or run 'synapse doctor'."
        raise WorkspaceNotReadyError(msg) from exc
    except WatchAlreadyRunning as exc:
        # The winner stops the daemon, rebuilds under the watch lock, and swaps the
        # database atomically, so the workspace reads as not-ready until it finishes.
        if not _await_concurrent_repair(root):
            msg = (
                f"Synapse workspace is {reason} and a concurrent repair did not finish "
                f"({exc}). Retry or run 'synapse doctor'."
            )
            raise WorkspaceNotReadyError(msg) from exc
        return root
    remaining = navigation_repair_reason(root)
    if remaining is not None:
        msg = (
            f"Synapse workspace is still {remaining} after an automatic repair. "
            "Call synapse_ensure_workspace or run 'synapse doctor'."
        )
        raise WorkspaceNotReadyError(msg)
    return root


def repair_running_watch(root: Path) -> str | None:
    """Coordinate any live writer handoff before setup or doctor indexes directly."""
    watch = read_watch_status(root)
    if not watch.running or not pid_is_running(watch.pid):
        return None
    reason = navigation_repair_reason(root)
    if reason is None:
        return None
    ensure_navigation_ready(root)
    contract = watch.writer_contract_version
    return f"repaired {reason} (previous writer contract {contract or 'unknown'})"


def ensure_workspace(
    workspace_path: str | Path,
    *,
    offline: bool = False,
    force: bool = False,
) -> EnsureWorkspaceResult:
    """Install parsers, initialize the index, and ensure a healthy daemon."""
    root = require_workspace_path(workspace_path)
    record_workspace_use(root)
    # Explicit setup can install parsers that offline navigation could not use.
    with suppress(WorkspaceNotReadyError):
        _join_preview(root, wait=True)
    missing = missing_grammars()

    if missing and offline:
        msg = (
            f"{len(missing)} supported tree-sitter grammars are missing. "
            "Rerun without offline mode or run 'synapse grammars install'."
        )
        raise ValueError(msg)

    if missing:
        install_grammars()
    result = _prepare_workspace(root, force=force, reindex=bool(missing))
    assert result is not None
    return result


def _prepare_workspace(
    root: Path,
    *,
    force: bool = False,
    reindex: bool = False,
    navigation: bool = False,
) -> EnsureWorkspaceResult | None:
    initialized_before = read_metadata(root) is not None
    bootstrap = None
    if navigation:
        # First-run presets must be in effect when deciding which files need parsers.
        if not initialized_before:
            bootstrap = bootstrap_project_ignores(root)
        _require_navigation_grammars(root)

    watch_before = read_watch_status(root)
    daemon_alive = watch_before.running and pid_is_running(watch_before.pid)
    if daemon_alive:
        reject_newer_writer(watch_before)
    writer_reason = watch_writer_reason(watch_before) if daemon_alive else None
    daemon_healthy_before = (
        daemon_alive
        and not watch_before.degraded
        and not watch_before.needs_reconcile
        and writer_reason is None
    )

    # A stale reference fingerprint means the persisted relations were produced by
    # older extraction semantics and must be rebuilt, not incrementally reused.
    fingerprint_stale = reference_index_is_stale(root)
    maintenance_reason = index_maintenance_reason(db_file_path(root))
    missing_access_index = maintenance_reason == "missing-relation-index"
    handle_reason = None if missing_access_index else maintenance_reason
    # Anything a writer we cannot identify produced is rebuilt rather than incrementally
    # reused, and an incomplete handle set is not repairable in place while that writer
    # is free to reinsert null handles on its next batch.
    untrusted_writes = handle_reason is not None or writer_reason is not None
    force_index = (
        force
        or fingerprint_stale
        or untrusted_writes
        or (reindex and daemon_alive and not db_file_path(root).exists())
    )
    should_index = not initialized_before or force_index or reindex

    # A forced rebuild takes the watch lock, so a live daemon must stop first;
    # schema migration also only ever runs on this indexing path. The stop precedes
    # every write, so a stale writer cannot reintroduce what the rebuild repairs.
    if daemon_alive and (force_index or watch_before.degraded or writer_reason is not None):
        request_watch_stop(
            root, expected_pid=watch_before.pid, expected_session=watch_before.shared_session
        )
        if not wait_for_watch_to_stop(root):
            msg = f"Watch daemon did not stop for {root} ({writer_reason or 'repair'})."
            raise WorkspaceNotReadyError(msg)

    # Seed ignore rules before the first crawl, so the initial index already honors them.
    if not initialized_before and not navigation:
        bootstrap = bootstrap_project_ignores(root)

    if should_index:
        indexed = index_workspace(root, force=force_index)
        index_payload: dict[str, object] = {
            "files": indexed.total_files,
            "symbols": indexed.total_symbols,
            "languages": indexed.languages,
        }
    daemon = ensure_watch_daemon(root)
    if navigation:
        # Navigation rechecks readiness and never consumes setup diagnostics.
        return None
    if not should_index:
        stats = SymbolIndex(db_path(root)).workspace_stats()
        index_payload = {
            "files": stats["files"],
            "symbols": stats["symbols"],
            "languages": stats["languages"],
        }

    if not initialized_before:
        action = "initialized"
    elif should_index or not daemon_healthy_before or missing_access_index:
        action = "repaired"
    else:
        action = "reused"

    return EnsureWorkspaceResult(
        workspace_path=str(root),
        action=action,
        initialized=True,
        daemon={
            "running": daemon.running,
            "degraded": daemon.degraded,
            "backend": daemon.backend,
            "pid": daemon.pid,
            "writer_contract_version": daemon.writer_contract_version,
        },
        index=index_payload,
        runtime=runtime_provenance().to_payload(),
        ignore_bootstrap=_bootstrap_payload(bootstrap),
        repair=_repair_payload(
            writer_reason=writer_reason,
            maintenance_reason=maintenance_reason,
            replaced_for_access_index=missing_access_index
            and daemon_alive
            and daemon.pid != watch_before.pid,
            fingerprint_stale=fingerprint_stale,
            rebuilt=should_index,
        ),
    )


def _repair_payload(
    *,
    writer_reason: str | None,
    maintenance_reason: str | None,
    replaced_for_access_index: bool,
    fingerprint_stale: bool,
    rebuilt: bool,
) -> dict[str, object] | None:
    """Explain why a call repaired anything, so a daemon restart is never unexplained."""
    reasons = [
        reason
        for reason in (
            writer_reason,
            maintenance_reason,
            "stale-references" if fingerprint_stale else None,
        )
        if reason is not None
    ]
    if not reasons:
        return None
    stopped = writer_reason or (maintenance_reason if replaced_for_access_index else None)
    return {"reasons": reasons, "daemon_stopped": stopped, "rebuilt": rebuilt}


def _bootstrap_payload(result: IgnoreWriteResult | None) -> dict[str, object] | None:
    """Report a generated .synapseignore, since it is a write into the user's repository."""
    if result is None:
        return None
    return {"path": str(result.path), "patterns": len(result.added)}
