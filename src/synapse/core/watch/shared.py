"""Local host for automatic watch sessions on macOS and Linux."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import socket
import sqlite3
import stat
import struct
import subprocess
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType
from uuid import uuid4

from synapse import __version__
from synapse.core.config import config_file_path
from synapse.core.index import SymbolIndex
from synapse.core.indexing import reference_extraction_fingerprint
from synapse.core.provenance import installation_changed
from synapse.core.trust import SESSION_GRANT, is_trusted
from synapse.core.watch.daemon import DEFAULT_START_TIMEOUT_S, WatchDaemonError
from synapse.core.watch.project import project_workspace
from synapse.core.watch.semantic import PathOwners, SemanticWorkspace
from synapse.core.watch.state import WatchStatus, read_watch_status
from synapse.core.watch.supervisor import AUTO_WATCH_ENV, run_watch_foreground
from synapse.core.workspace import (
    DATA_ROOT_ENV_VAR,
    data_root,
    db_path,
    logs_dir,
    require_workspace_path,
    shared_watch_enabled,
    watch_events_requested,
    watch_idle_timeout_s,
    workspaces_dir,
)

if sys.platform != "win32":
    import fcntl

_LIMIT = 8192


def _directory() -> Path:
    # Darwin limits sockaddr_un.sun_path to 104 bytes, including the terminator.
    key = hashlib.sha256(os.fsencode(workspaces_dir().resolve())).hexdigest()[:24]
    directory = Path("/tmp") / f"synapse-{os.geteuid()}-{key}"
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise PermissionError("Unsafe shared watch directory")
    return directory


def _check_peer(peer: socket.socket) -> None:
    if sys.platform == "darwin":
        import ctypes

        user, group = ctypes.c_uint(), ctypes.c_uint()
        if ctypes.CDLL(None).getpeereid(peer.fileno(), ctypes.byref(user), ctypes.byref(group)):
            raise PermissionError("Cannot verify shared watch peer")
        uid = user.value
    else:
        credentials = peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("iII"))
        _, uid, _ = struct.unpack("iII", credentials)
    if uid != os.geteuid():
        raise PermissionError("Unexpected shared watch peer")


def _settings() -> list[object]:
    return [
        __version__,
        reference_extraction_fingerprint(),
        str(config_file_path().resolve()),
        watch_idle_timeout_s(),
        os.getenv("SYNAPSE_BRANCH_SNAPSHOTS") != "0",
        os.getenv("SYNAPSE_WORKTREE_REUSE") != "0",
    ]


def _receive(peer: socket.socket, timeout: float = 1) -> dict[str, object]:
    deadline = time.monotonic() + timeout
    data = bytearray()
    while len(data) < _LIMIT:
        peer.settimeout(max(0, deadline - time.monotonic()))
        chunk = peer.recv(_LIMIT - len(data))
        if not chunk:
            raise ConnectionResetError("Shared watch disconnected")
        data.extend(chunk)
        if b"\n" in chunk:
            message = json.loads(data)
            if isinstance(message, dict):
                return message
            break
    raise ValueError("Invalid shared watch message")


def _launch(directory: Path) -> bool:
    # The inherited descriptor keeps the election lock across parent exit and exec.
    with (directory / "owner.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        process = subprocess.Popen(
            [sys.executable, "-P", "-m", "synapse.core.watch.shared", str(lock.fileno())],
            cwd=directory,
            env={**os.environ, AUTO_WATCH_ENV: "1", DATA_ROOT_ENV_VAR: str(data_root())},
            pass_fds=(lock.fileno(),),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        threading.Thread(target=process.wait, daemon=True).start()
        return True


def _exchange(directory: Path, wire: bytes, timeout: float = 1) -> dict[str, object]:
    with socket.socket(socket.AF_UNIX) as peer:
        peer.settimeout(1)
        peer.connect(str(directory / "control"))
        _check_peer(peer)
        peer.sendall(wire)
        return _receive(peer, timeout)


def _request(root: Path, command: dict[str, object]) -> int:
    start = command["op"] == "start"
    launched = False
    wire = json.dumps({"v": 1, "root": str(root), **command}).encode() + b"\n"
    if len(wire) > _LIMIT:
        raise WatchDaemonError("Shared watch request too large")
    deadline = time.monotonic() + DEFAULT_START_TIMEOUT_S
    try:
        directory = _directory()
        while time.monotonic() < deadline:
            try:
                reply = _exchange(directory, wire)
            except (
                FileNotFoundError,
                ConnectionRefusedError,
                ConnectionResetError,
                BrokenPipeError,
            ):
                if not start:
                    raise
                if not launched:
                    launched = _launch(directory)
            else:
                if start and reply.get("retry") is True:
                    time.sleep(0.03)
                    continue
                if start and reply.get("conflict") is True:
                    raise WatchDaemonError(
                        "Shared watch version or settings differ. Use matching clients or stop "
                        "the active workspaces before retrying."
                    )
                pid, session = reply.get("pid"), reply.get("session")
                if type(pid) is not int or pid <= 0 or not isinstance(session, str) or not session:
                    raise WatchDaemonError(f"Shared watch request rejected for {root}")
                if not start:
                    return pid
                # A previous idle session can have the very same PID.
                while time.monotonic() < deadline:
                    status = read_watch_status(root)
                    if status.pid == pid and status.shared_session == session:
                        return pid
                    time.sleep(0.01)
            time.sleep(0.03)
    except (OSError, ValueError, RecursionError) as exc:
        raise WatchDaemonError(f"Shared watch unavailable for {root}: {exc}") from exc
    raise WatchDaemonError(f"Timed out starting shared watch for {root}")


def start_shared_watch(root: Path, interval: int | None) -> int:
    if installation_changed():
        raise WatchDaemonError("Restart Synapse after upgrading")
    return _request(
        root,
        {
            "op": "start",
            "settings": _settings(),
            "interval": interval,
            "events": watch_events_requested(),
        },
    )


def stop_shared_watch(root: Path, status: WatchStatus) -> None:
    if not status.shared_session:
        raise WatchDaemonError("Missing shared watch session")
    _request(root, {"op": "stop", "pid": status.pid, "session": status.shared_session})


@dataclass(slots=True)
class _Session:
    token: str
    stop: threading.Event
    thread: threading.Thread
    lookup: threading.Lock = field(default_factory=threading.Lock)
    previous: SemanticWorkspace | None = None
    expires: float = 0


def _environment() -> str | None:
    # Never delegate a session grant or an explicit project to another process.
    if SESSION_GRANT in os.environ or "SYNAPSE_CSHARP_PROJECT" in os.environ:
        return None
    skip = {AUTO_WATCH_ENV, DATA_ROOT_ENV_VAR, "_", "PWD", "OLDPWD", "SHLVL", "CODEX_TOOL_CALL_ID"}
    env = {k: v for k, v in os.environ.items() if k not in skip}
    raw = json.dumps([sys.executable, _settings(), env], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def shared_definition(root: Path, caller: str, line: int, column: int) -> str | None:
    """Try an existing compatible session. Never launch a watcher for analysis."""
    if not shared_watch_enabled() or not is_trusted(root):
        return None
    status = read_watch_status(root)
    if not status.shared_session or not (environment := _environment()):
        return None
    request = dict(
        v=1,
        op="definition",
        root=str(root),
        session=status.shared_session,
        environment=environment,
        caller=caller,
        line=line,
        column=column,
    )
    wire = json.dumps(request).encode() + b"\n"
    if len(wire) > _LIMIT:
        return None
    try:
        reply = _exchange(_directory(), wire, timeout=60)
    except (FileNotFoundError, ConnectionRefusedError):
        return None
    except TimeoutError:
        reply = {"busy": True}
    if reply.get("busy") and is_trusted(root):
        from synapse.core.navigation import render_definition

        return render_definition({"gap": "pending"}, "saved-call-definition")
    result = reply.get("result")
    return result if isinstance(result, str) and is_trusted(root) else None


def _definition(
    peer: socket.socket, session: _Session, root: Path, caller: str, line: int, column: int
) -> None:
    from synapse.core.navigation import resolve_call_use

    with peer:
        try:
            previous, session.previous = session.previous, None
            host = project_workspace(root)
            raw = resolve_call_use(
                SymbolIndex(db_path(root), read_only=True),
                host or PathOwners(root, {}),
                caller,
                line,
                column,
                previous=previous,
                stop=session.stop,
            )
            if session.stop.is_set() or not session.thread.is_alive() or not is_trusted(root):
                peer.sendall(b"{}\n")
                return
            session.expires = time.monotonic() + 60
            session.previous = host
            peer.sendall(json.dumps({"result": raw}).encode() + b"\n")
        except (OSError, sqlite3.Error, ValueError, RuntimeError):
            return
        finally:
            session.lookup.release()


def _dispatch(
    peer: socket.socket,
    request: dict[str, object],
    sessions: dict[Path, _Session],
    slots: threading.Semaphore,
    startup_slot: threading.Semaphore,
) -> dict[str, object] | None:
    raw = request.get("root")
    if (
        type(request.get("v")) is not int
        or request.get("v") != 1
        or not isinstance(raw, str)
        or not Path(raw).is_absolute()
    ):
        return {}
    root = require_workspace_path(raw)
    if str(root) != raw:
        return {}
    current = sessions.get(root)
    if request.get("op") == "definition":
        caller, line, column = request.get("caller"), request.get("line"), request.get("column")
        if (
            not current
            or current.stop.is_set()
            or not current.thread.is_alive()
            or request.get("session") != current.token
            or not isinstance(caller, str)
            or not caller.strip()
            or type(line) is not int
            or line < 1
            or type(column) is not int
            or column < 1
            or not request.get("environment")
            or request["environment"] != _environment()
            or installation_changed()
            or not is_trusted(root)
        ):
            return {}
        # The control loop must still accept start and stop while a compiler runs.
        worker = peer.dup()
        if not current.lookup.acquire(blocking=False):
            worker.close()
            return {"busy": True}
        try:
            threading.Thread(
                target=_definition, args=(worker, current, root, caller, line, column)
            ).start()
        except RuntimeError:
            worker.close()
            current.lookup.release()
            raise
        return None
    if request.get("op") == "stop":
        if (
            not current
            or type(request.get("pid")) is not int
            or request.get("pid") != os.getpid()
            or request.get("session") != current.token
        ):
            return {}
        current.stop.set()
    elif request.get("op") == "start":
        interval = request.get("interval")
        if interval is not None and (type(interval) is not int or interval <= 0):
            return {}
        if installation_changed():
            return {"retry": True}
        if request.get("settings") != _settings():
            # A stopped host keeps its socket briefly after the last workspace exits.
            if any(s.thread.is_alive() and not s.stop.is_set() for s in sessions.values()):
                return {"conflict": True}
            return {"retry": True}
        if current and current.thread.is_alive():
            # Stopped status is published just before the worker releases its lock.
            status = read_watch_status(root)
            if current.stop.is_set() or (
                status.shared_session == current.token and not status.running
            ):
                return {"retry": True}
        else:
            token, stop = uuid4().hex, threading.Event()

            def run() -> None:
                try:
                    run_watch_foreground(
                        root,
                        poll_interval_s=interval,
                        stop_event=stop,
                        work_slots=slots,
                        startup_slot=startup_slot,
                        shared_session=token,
                        events=request.get("events") is True,
                    )
                except Exception:
                    with (logs_dir(root) / "watch.log").open("a", encoding="utf-8") as log:
                        traceback.print_exc(file=log)

            current = _Session(token, stop, threading.Thread(target=run))
            current.thread.start()
            sessions[root] = current
    else:
        return {}
    return {"pid": os.getpid(), "session": current.token}


def _serve(listener: socket.socket) -> None:
    sessions: dict[Path, _Session] = {}
    slots = threading.BoundedSemaphore(2)
    startup_slot = threading.BoundedSemaphore(1)
    exiting = False

    def shutdown(_signum: int, _frame: FrameType | None) -> None:
        nonlocal exiting
        exiting = True

    signal.signal(signal.SIGTERM, shutdown)
    listener.settimeout(0.2)
    deadline = time.monotonic() + DEFAULT_START_TIMEOUT_S
    try:
        while not exiting:
            sessions = {root: s for root, s in sessions.items() if s.thread.is_alive()}
            for session in sessions.values():
                if session.previous and time.monotonic() >= session.expires:
                    session.previous = None
            if sessions:
                deadline = time.monotonic() + 0.6
            elif time.monotonic() >= deadline:
                break
            try:
                peer, _ = listener.accept()
            except TimeoutError:
                continue
            with peer:
                try:
                    _check_peer(peer)
                    reply = _dispatch(peer, _receive(peer), sessions, slots, startup_slot)
                    if reply is not None:
                        peer.sendall(json.dumps(reply).encode() + b"\n")
                except (OSError, ValueError, RecursionError, RuntimeError):
                    continue
    finally:
        listener.close()
        for session in sessions.values():
            session.stop.set()
        for session in sessions.values():
            session.thread.join()


def _main(fd: int) -> None:
    directory = _directory()
    if not shared_watch_enabled() or not os.path.samestat(
        os.fstat(fd), (directory / "owner.lock").stat()
    ):
        raise RuntimeError("Missing shared watch owner lock")
    os.set_inheritable(fd, False)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    path = directory / "control"
    if path.is_socket():
        path.unlink()
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        try:
            path.chmod(0o600)
            listener.listen(64)
            _serve(listener)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    _main(int(sys.argv[1]))
