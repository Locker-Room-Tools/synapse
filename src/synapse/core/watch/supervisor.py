"""Watch lifecycle, singleton lock, and polling supervisor."""

from __future__ import annotations

import os
import signal
import stat
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import FrameType
from typing import Any, Literal

from synapse.core.config import WatchConfig, load_user_config
from synapse.core.index import index_maintenance_reason, install_relation_index
from synapse.core.indexing.branches import IdleBranch, branch_ref, idle_hint
from synapse.core.provenance import installation_changed
from synapse.core.watch.backend import watch_backend
from synapse.core.watch.reconcile import PollingSweep, reconcile_branch_change, reconcile_workspace
from synapse.core.watch.state import (
    ERROR_ACCESS_DENIED,
    ERROR_INVALID_PARAMETER,
    WatchStatus,
    current_writer_provenance,
    pid_is_running,
    read_unfinished_journal,
    read_watch_status,
    truncate_journal,
    utc_now,
    write_watch_status,
)
from synapse.core.workspace import (
    EVENT_RESUME_S,
    data_dir_path,
    data_root,
    db_file_path,
    normalize_workspace_path,
    require_workspace_path,
    retry_windows_sharing_violation,
    watch_events_requested,
    watch_idle_timeout_s,
    workspace_id,
)

type SignalHandler = Callable[[int, FrameType | None], Any] | int | signal.Handlers | None

_LOCK_OWNER_INITIALIZATION_S = 5.0
_STOP_POLL_INTERVAL_S = 0.2
_STARTUP_SLOT_WAIT_S = 0.05
_WINDOWS_STOP_WAIT_MS = 5_000
AUTO_WATCH_ENV = "_SYNAPSE_AUTO_WATCH"


class WatchAlreadyRunning(RuntimeError):
    """Raised when another daemon owns the workspace watch lock."""


class WatchLock:
    """Advisory singleton lock backed by an exclusive lock file."""

    def __init__(self, workspace_path: str | Path, *, allow_missing: bool = False) -> None:
        self.root = (normalize_workspace_path if allow_missing else require_workspace_path)(
            workspace_path
        )
        self.path = data_dir_path(self.root) / "watch.lock"
        self._fd: int | None = None

    @classmethod
    def for_handoff(cls, root: Path) -> WatchLock:
        """Elect one caller to stop the incumbent before it releases the watch lock."""
        lock = cls(root)
        lock.path = lock.path.with_name("watch-handoff.lock")
        return lock

    @classmethod
    def for_maintenance(cls, task: Literal["cache-gc", "updates"]) -> WatchLock:
        """Serialize a maintenance task across workspaces sharing the same data root."""
        lock = cls(data_root())
        lock.path = lock.root / f"{task}.lock"
        return lock

    def acquire(self) -> None:
        """Acquire the workspace watch lock or raise when a live owner exists."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        while True:
            try:
                self._fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError as exc:
                owner_pid = self._read_owner_pid()
                if pid_is_running(owner_pid):
                    msg = f"watch daemon already running for {self.root} (pid {owner_pid})"
                    raise WatchAlreadyRunning(msg) from exc
                if owner_pid is None and self._owner_is_initializing():
                    msg = f"watch lock owner is initializing for {self.root}"
                    raise WatchAlreadyRunning(msg) from exc
                self._reclaim_stale_lock()
                continue
            os.write(self._fd, f"{os.getpid()}\n".encode())
            return

    def _reclaim_stale_lock(self) -> None:
        # Keep this file: deleting a mutex file would let contenders lock different inodes.
        with self.path.with_suffix(".reclaim").open("a+b") as mutex:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(mutex.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(mutex, fcntl.LOCK_EX)
            if not self.path.exists():
                return
            if not self.has_owner():
                retry_windows_sharing_violation(lambda: self.path.unlink(missing_ok=True))

    def has_owner(self) -> bool:
        """Check for a live or initializing owner without acquiring the lock."""
        pid = self._read_owner_pid()
        return pid_is_running(pid) or (pid is None and self._owner_is_initializing())

    def release(self) -> None:
        """Release the lock file."""
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
        retry_windows_sharing_violation(lambda: self.path.unlink(missing_ok=True))

    def _read_owner_pid(self) -> int | None:
        try:
            text = self.path.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        try:
            return int(text.splitlines()[0])
        except (IndexError, ValueError):
            return None

    def _owner_is_initializing(self) -> bool:
        """Whether a fresh lock may still be between atomic creation and PID write."""
        try:
            age = time.time() - self.path.stat().st_mtime
        except OSError:
            return False
        # Filesystem timestamps can lead the Python wall clock slightly on Windows.
        return abs(age) < _LOCK_OWNER_INITIALIZATION_S

    def __enter__(self) -> WatchLock:
        self.acquire()
        return self

    def __exit__(self, *_: object) -> None:
        self.release()


def _workspace_gone(root: Path) -> bool:
    try:
        return not stat.S_ISDIR(root.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return True


def _last_use(marker: Path) -> float | None:
    try:
        info = marker.lstat()
    except OSError:
        return None
    return info.st_mtime if stat.S_ISREG(info.st_mode) else None


def _idle(root: Path, started: float, timeout: float) -> bool:
    last_used = _last_use(data_dir_path(root) / "last-used")
    return time.time() - (last_used if last_used is not None else started) >= timeout


def _resume_hint(root: Path, status: WatchStatus) -> IdleBranch | None:
    try:
        prior = read_watch_status(root)
    except (OSError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return None
    if (
        not prior.running
        and prior.needs_reconcile
        and prior.stopped_at
        and prior.workspace_id == status.workspace_id
        and prior.workspace_path == str(root)
        and prior.writer_contract_version == status.writer_contract_version
    ):
        return IdleBranch.parse(prior.idle_branch)
    return None


@contextmanager
def _work_slot(
    slots: threading.Semaphore | None,
    stop: threading.Event,
    startup_slot: threading.Semaphore | None = None,
) -> Iterator[bool]:
    """Bound concurrent scans without making a queued watcher wait for another root to stop."""
    if slots is None:
        yield True
        return
    timeout = _STARTUP_SLOT_WAIT_S if startup_slot is not None else _STOP_POLL_INTERVAL_S
    while not stop.is_set():
        # A first scan blocks navigation. Allow one extra scan under sustained contention.
        permit = slots
        if not slots.acquire(timeout=timeout):
            if startup_slot is None or not startup_slot.acquire(blocking=False):
                continue
            permit = startup_slot
        try:
            yield not stop.is_set()
        finally:
            permit.release()
        return
    yield False


def _sweep_delay(
    interval: int, previous: int, *, quiet: bool, adaptive: bool, full_interval: int
) -> int:
    """Back off only after an unchanged safety scan on a healthy event stream."""
    if not adaptive or not quiet:
        return interval
    return max(interval, min(previous * 2, 30, full_interval))


def run_watch_foreground(
    workspace_path: str | Path = ".",
    *,
    poll_interval_s: int | None = None,
    once: bool = False,
    stop_event: threading.Event | None = None,
    work_slots: threading.Semaphore | None = None,
    shared_session: str | None = None,
    startup_slot: threading.Semaphore | None = None,
    events: bool | None = None,
) -> WatchStatus:
    """Run the watch supervisor in the current process using polling reconcile mode."""
    root = require_workspace_path(workspace_path)
    config = load_user_config().watch
    interval = poll_interval_s or config.poll_interval_s
    if events is None:
        events = watch_events_requested()
    backend = watch_backend(root, events=events and not once)
    local_stop = stop_event or threading.Event()
    automatic = not once and os.environ.get(AUTO_WATCH_ENV) == "1"
    adaptive = automatic and poll_interval_s is None and interval == WatchConfig().poll_interval_s
    delay = interval
    idle_timeout = watch_idle_timeout_s() if automatic else 0
    started_s = time.time()
    signal_stop = False

    def handle_sigterm(_signum: int, _frame: FrameType | None) -> None:
        # A signal can interrupt the same thread while it holds the event's lock.
        nonlocal signal_stop
        signal_stop = True

    previous_sigterm = _install_signal_handler(handle_sigterm)
    started_at = utc_now()
    status = _status(
        root,
        running=True,
        backend=backend.name,
        started_at=started_at,
        pid=os.getpid(),
    )
    if shared_session:
        status = replace(status, backend="shared-polling", shared_session=shared_session)
    lock = WatchLock(root)
    acquired = False
    backend_started = False

    try:
        lock.acquire()
        acquired = True
        previous_branch: str | IdleBranch | None = _resume_hint(root, status)
        write_watch_status(root, status)
        with _work_slot(work_slots, local_stop, startup_slot) as allowed:
            if allowed:
                database = db_file_path(root)
                if index_maintenance_reason(database) == "missing-relation-index":
                    install_relation_index(database)
                _replay_startup_journal(root)
        if allowed:
            backend.start()
            backend_started = True
        sweep = PollingSweep(config.reconcile_interval_s)
        retries = 0
        marker = (
            data_dir_path(root) / "last-used" if adaptive and backend.name == "events" else None
        )
        last_use = _last_use(marker) if marker else None
        while not signal_stop and not local_stop.is_set():
            if _workspace_gone(root):
                break
            if (
                automatic
                and status.last_full_sweep_ts
                and (
                    installation_changed()
                    or (idle_timeout and _idle(root, started_s, idle_timeout))
                )
            ):
                hint = (
                    idle_hint(root, previous_branch) if isinstance(previous_branch, str) else None
                )
                status = _replace_status(status, needs_reconcile=True, idle_branch=hint)
                break
            started = utc_now()
            status = _replace_status(
                status,
                backend=f"shared-{backend.name}" if shared_session else backend.name,
                last_reconcile_started_at=started,
            )
            write_watch_status(root, status)
            try:
                with _work_slot(work_slots, local_stop, startup_slot) as allowed:
                    if not allowed:
                        break
                    current_branch = branch_ref(root)
                    changed = previous_branch != current_branch
                    if changed:
                        sweep = PollingSweep(config.reconcile_interval_s)
                    if previous_branch and current_branch and previous_branch != current_branch:
                        reconcile_branch_change(root, previous_branch, current_branch)
                    else:
                        changed = sweep.poll(root) or changed
                retries = 0
                if current_branch != branch_ref(root):
                    sweep = PollingSweep(config.reconcile_interval_s)
                    previous_branch = None
                    status = _replace_status(status, needs_reconcile=True)
                    continue
                previous_branch = current_branch
                startup_slot = None
                delay = _sweep_delay(
                    interval,
                    delay,
                    quiet=bool(status.last_full_sweep_ts) and not changed,
                    adaptive=adaptive and backend.name == "events",
                    full_interval=config.reconcile_interval_s,
                )
                finished = utc_now()
                status = _replace_status(
                    status,
                    pending=0,
                    needs_reconcile=False,
                    last_full_sweep_ts=finished,
                    last_reconcile_finished_at=finished,
                )
            except Exception as exc:
                # Git can remove a linked checkout during the sweep.
                vanished = isinstance(exc, (FileNotFoundError, NotADirectoryError))
                if vanished and _workspace_gone(root):
                    break
                if vanished and previous_branch and retries < 2:
                    retries += 1
                    local_stop.wait(0.05)
                    continue
                status = _status_with_error(status, str(exc))
                write_watch_status(root, status)
                raise
            write_watch_status(root, status)
            if once:
                break
            now = time.monotonic()
            deadline = now + delay
            if delay > interval and sweep.deadline:
                deadline = min(deadline, max(now + interval, sweep.deadline))
            while not signal_stop:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                wake = backend.wait(local_stop, min(remaining, _STOP_POLL_INTERVAL_S))
                if marker and backend.name == "events":
                    current_use = _last_use(marker)
                    if current_use is not None and last_use is not None:
                        wake |= current_use - last_use >= EVENT_RESUME_S
                    last_use = current_use
                if wake:
                    delay = interval
                    break
    finally:
        if signal_stop:
            local_stop.set()
        if backend_started:
            backend.stop()
        if acquired:
            stopped = utc_now()
            status = _replace_status(status, running=False, stopped_at=stopped, pending=0)
            try:
                # A workspace-local data directory may have disappeared with the checkout.
                if lock.path.parent.is_dir():
                    write_watch_status(root, status)
            finally:
                lock.release()
        _restore_signal_handler(previous_sigterm)
    return status


def request_watch_stop(
    workspace_path: str | Path,
    *,
    expected_pid: int | None = None,
    expected_session: str | None = None,
) -> WatchStatus:
    """Stop one observed session. Never signal a shared process."""
    root = require_workspace_path(workspace_path)
    status = read_watch_status(root)
    if expected_pid is not None and (status.pid != expected_pid or not status.running):
        return status
    if expected_session is not None and status.shared_session != expected_session:
        return status
    if status.running and pid_is_running(status.pid):
        if status.backend.startswith("shared-") or status.shared_session is not None:
            from synapse.core.watch.shared import stop_shared_watch

            stop_shared_watch(root, status)
            return status
        assert status.pid is not None
        try:
            os.kill(status.pid, signal.SIGTERM)
            return status
        except ProcessLookupError:
            pass
        except OSError as exc:
            if sys.platform != "win32" or exc.winerror not in {
                ERROR_ACCESS_DENIED,
                ERROR_INVALID_PARAMETER,
            }:
                raise
            # A competing stop can leave termination pending after access is denied.
            if exc.winerror == ERROR_ACCESS_DENIED and pid_is_running(
                status.pid, windows_wait_ms=_WINDOWS_STOP_WAIT_MS
            ):
                raise
    if expected_pid is not None:
        # A replacement may already own the workspace and be publishing its status.
        return read_watch_status(root)
    stopped = _replace_status(status, running=False, stopped_at=utc_now(), pending=0)
    write_watch_status(root, stopped)
    return stopped


def _status(
    root: Path,
    *,
    running: bool,
    backend: str,
    started_at: str | None,
    pid: int | None,
) -> WatchStatus:
    writer = current_writer_provenance()
    return WatchStatus(
        writer_contract_version=writer.contract_version,
        writer_package_version=writer.package_version,
        writer_package_location=writer.package_location,
        workspace_path=str(root),
        workspace_id=workspace_id(root),
        running=running,
        needs_reconcile=True,
        backend=backend,
        degraded=False,
        pending=0,
        pid=pid,
        started_at=started_at,
        stopped_at=None,
        last_event_ts=None,
        last_full_sweep_ts=None,
        last_reconcile_started_at=None,
        last_reconcile_finished_at=None,
        errors_count=0,
        errors=[],
    )


def _replace_status(status: WatchStatus, **updates: Any) -> WatchStatus:
    return replace(status, **updates)


def _status_with_error(status: WatchStatus, error: str) -> WatchStatus:
    errors = [*status.errors, error][-10:]
    return _replace_status(status, errors_count=status.errors_count + 1, errors=errors)


def _replay_startup_journal(root: Path) -> None:
    unfinished = read_unfinished_journal(root)
    if unfinished:
        reconcile_workspace(root)
        truncate_journal(root)


def _install_signal_handler(handler: Callable[[int, FrameType | None], None]) -> SignalHandler:
    if threading.current_thread() is not threading.main_thread():
        return None
    previous = signal.getsignal(signal.SIGTERM)

    signal.signal(signal.SIGTERM, handler)
    return previous


def _restore_signal_handler(previous: SignalHandler) -> None:
    if previous is None or threading.current_thread() is not threading.main_thread():
        return
    signal.signal(signal.SIGTERM, previous)
