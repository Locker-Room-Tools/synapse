"""Private, single-controller watch experiment for disposable workspaces only."""

import os
import threading
import time
from dataclasses import dataclass, field
from multiprocessing import get_context
from multiprocessing.connection import Connection
from pathlib import Path
from uuid import uuid4

from synapse.core.provenance import installation_changed
from synapse.core.watch import read_watch_status, run_watch_foreground
from synapse.core.watch.supervisor import AUTO_WATCH_ENV
from synapse.core.workspace import record_workspace_use


@dataclass(slots=True)
class _Watch:
    token: str = field(default_factory=lambda: uuid4().hex)
    stop: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread = field(init=False)
    error: str = ""

    def run(self, root: Path, slots: threading.Semaphore, interval: int) -> None:
        try:
            run_watch_foreground(
                root, stop_event=self.stop, work_slots=slots, poll_interval_s=interval
            )
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"


def _serve(pipe: Connection, base: Path, limit: int, interval: int) -> None:
    # Private stores keep legacy clients that signal an entire PID out of this experiment.
    os.environ["SYNAPSE_DATA_DIR"] = str(base / "data")
    os.environ[AUTO_WATCH_ENV] = "1"
    slots = threading.BoundedSemaphore(limit)
    watches: dict[Path, _Watch] = {}
    try:
        while True:
            action, root, token = pipe.recv()
            if action == "close":
                break
            if root.parent != base / "trees" or root.resolve() != root:
                pipe.send(("invalid", ""))
                continue
            watch = watches.get(root)
            if action == "start":
                if installation_changed():
                    pipe.send(("upgraded", ""))
                    continue
                if not root.is_dir():
                    pipe.send(("invalid", ""))
                    continue
                if watch and watch.thread.is_alive() and watch.stop.is_set():
                    pipe.send(("stopping", ""))
                    continue
                record_workspace_use(root)
            if action == "start" and (watch is None or not watch.thread.is_alive()):
                watch = _Watch()
                watch.thread = threading.Thread(target=watch.run, args=(root, slots, interval))
                watches[root] = watch
                watch.thread.start()
            if watch is None or (action != "start" and watch.token != token):
                pipe.send(("stale", ""))
            elif action == "start":
                pipe.send(("started", watch.token))
            elif not watch.thread.is_alive():
                pipe.send(("failed" if watch.error else "stopped", watch.error))
            elif action == "stop" or watch.stop.is_set():
                watch.stop.set()
                pipe.send(("stopping", ""))
            else:
                try:
                    status = read_watch_status(root)
                except (
                    OSError,
                    ValueError,
                    TypeError,
                    AttributeError,
                    OverflowError,
                    RecursionError,
                ):
                    pipe.send(("starting", ""))
                    continue
                ready = (
                    status.pid == os.getpid()
                    and status.running
                    and not status.degraded
                    and not status.needs_reconcile
                    and status.last_full_sweep_ts is not None
                )
                pipe.send(("ready" if ready else "starting", ""))
    except EOFError:
        pass
    finally:
        for watch in watches.values():
            watch.stop.set()
        for watch in watches.values():
            watch.thread.join()
        pipe.close()


class WatchHost:
    """One private child. After a crash only requested roots are reopened."""

    def __init__(self, base: Path, *, limit: int = 2, interval: int = 1) -> None:
        if limit < 1 or interval < 1:
            raise ValueError("Positive concurrency and poll interval required")
        self.base = base.resolve(strict=True)
        self.limit = limit
        self.interval = interval
        self._lock = threading.Lock()
        self._spawn()

    def _spawn(self) -> None:
        ctx = get_context("spawn")
        self._pipe, child = ctx.Pipe()
        self.process = ctx.Process(
            target=_serve, args=(child, self.base, self.limit, self.interval), daemon=True
        )
        self.process.start()
        child.close()

    def _request(self, action: str, root: Path, token: str) -> tuple[str, str]:
        with self._lock:
            if not self.process.is_alive():
                if action != "start":
                    return "stale", ""
                self.process.join()
                self._pipe.close()
                self._spawn()
            self._pipe.send((action, root.resolve(), token))
            if not self._pipe.poll(15):
                raise TimeoutError(action)
            state, detail = self._pipe.recv()
            return state, detail

    def start(self, root: Path) -> str:
        if installation_changed():
            raise RuntimeError("Restart the controller after upgrading Synapse")
        state, token = self._request("start", root, "")
        if state == "upgraded":
            raise RuntimeError("Restart the shared watcher after upgrading Synapse")
        if state == "stopping":
            raise RuntimeError(f"{root.name} is stopping")
        if state != "started":
            raise ValueError(root)
        return token

    def stop(self, root: Path, token: str) -> bool:
        state, _ = self._request("stop", root, token)
        return state == "stopping"

    def wait(self, root: Path, token: str, expected: str = "ready", timeout: float = 60) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state, detail = self._request("status", root, token)
            if state == expected:
                return
            if state not in {"starting", "stopping", "ready"}:
                raise RuntimeError(f"{root.name} {state} {detail}")
            time.sleep(0.02)
        raise TimeoutError(f"{root.name} did not reach {expected}")

    def close(self) -> None:
        with self._lock:
            if self.process.is_alive():
                self._pipe.send(("close", None, ""))
            self._pipe.close()
            self.process.join(30)
            if self.process.is_alive():
                self.process.kill()
                self.process.join()
                raise TimeoutError("Shared watcher did not shut down")
