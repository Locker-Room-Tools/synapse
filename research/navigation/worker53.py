"""POSIX research driver for a root-bound, single-request TypeScript process."""

import json
import os
import select
import signal
import subprocess
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from threading import Event, Lock, Timer, current_thread
from time import monotonic
from typing import Any

from research.navigation.native25 import group_exists
from research.navigation.native52 import Sources


class Worker:
    mode = "invalidate"
    script = Path(__file__).with_name("service53.cjs").resolve()

    def __init__(self, root: Path, compiler: Path, idle: float = 2.0) -> None:
        self.root = root
        self.compiler = compiler
        self.idle = idle
        self.lock = Lock()
        self.timer: Timer | None = None
        self.process: subprocess.Popen[bytes] | None = None
        self.pids: list[int] = []
        self.blocked = Event()
        self.evicted = Event()

    def _stop(self) -> None:
        proc = self.process
        if proc is None:
            return
        with proc:
            if proc.poll() is None:
                with suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=5)
        self.process = None
        assert not group_exists(proc.pid)

    def close(self) -> None:
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            self._stop()
            assert all(not group_exists(pid) for pid in self.pids)

    def _evict(self) -> None:
        with self.lock:
            if self.timer is current_thread():
                self._stop()
                self.evicted.set()

    def request(
        self,
        generation: str,
        sources: Sources,
        *,
        cancel: Event | None = None,
        action: str = "analyze",
        workspace: Path | None = None,
        read: Callable[[str], str] | None = None,
    ) -> dict[str, Any]:
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            if self.process is None:
                script = self.script
                self.process = subprocess.Popen(
                    ["node", "--expose-gc", script, self.compiler, self.mode, self.root],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    start_new_session=True,
                    cwd=script.parent,
                )
                self.pids.append(self.process.pid)
                self.evicted.clear()
            message = dict(
                workspace=str(workspace or self.root),
                generation=generation,
                sources=sources,
                action=action,
            )
            try:
                reply = self._exchange(self.process, message, cancel, read)
            except BaseException:
                self._stop()
                raise
            self.timer = Timer(self.idle, self._evict)
            self.timer.start()
            return reply

    def _exchange(
        self,
        proc: subprocess.Popen[bytes],
        message: dict[str, Any],
        cancel: Event | None,
        read: Callable[[str], str] | None,
    ) -> dict[str, Any]:
        assert proc.stdin and proc.stdout
        pending = memoryview((json.dumps(message) + "\n").encode())
        response = bytearray()
        deadline = monotonic() + 30
        while monotonic() < deadline:
            if cancel and cancel.is_set():
                raise InterruptedError("Superseded TypeScript request")
            if pending:
                if select.select([], [proc.stdin], [], 0.02)[1]:
                    sent = os.write(proc.stdin.fileno(), pending[: select.PIPE_BUF])
                    pending = pending[sent:]
                continue
            if not select.select([proc.stdout], [], [], 0.02)[0]:
                continue
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                # Reap a self-terminating worker before considering forced cleanup.
                status = proc.wait(timeout=1)
                raise EOFError(f"TypeScript worker exited {status}")
            response.extend(chunk)
            if len(response) > 8 * 1024 * 1024:
                raise ValueError("Worker response exceeds limit")
            if response.endswith(b"\n"):
                reply: dict[str, Any] = json.loads(response)
                assert reply["generation"] == message["generation"]
                if "read" in reply:
                    if read is None or not isinstance(reply["read"], str):
                        raise ValueError("Unexpected content request")
                    pending = memoryview((json.dumps(read(reply["read"])) + "\n").encode())
                    response.clear()
                    continue
                if not reply.get("blocked"):
                    return reply
                self.blocked.set()
                response.clear()
        raise TimeoutError("TypeScript worker timeout")
