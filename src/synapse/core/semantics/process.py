"""Cancellable one-shot local helpers for semantic workspaces."""

import asyncio
import os
import signal
import subprocess
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Any


def run_helper(
    name: str,
    command: list[Path],
    request: bytes,
    cancel: Event,
    *args: str,
    env: dict[str, str] | None = None,
) -> bytes | None:
    with subprocess.Popen(
        [*command, *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        cwd=command[-1].parent,
        env=env,
        start_new_session=os.name == "posix",
    ) as process:
        deadline = monotonic() + 30
        payload: bytes | None = request
        try:
            while not cancel.is_set():
                try:
                    output, _ = process.communicate(payload, timeout=0.05)
                except subprocess.TimeoutExpired:
                    if monotonic() >= deadline:
                        raise TimeoutError(f"{name} query timed out") from None
                    payload = None
                    continue
                if process.returncode:
                    raise RuntimeError(f"{name} exited with status {process.returncode}")
                return output
            return None
        finally:
            if process.poll() is None:
                with suppress(ProcessLookupError):
                    if os.name == "posix":
                        os.killpg(process.pid, signal.SIGKILL)
                    else:
                        process.kill()


@asynccontextmanager
async def async_process(
    cwd: Path,
    binary: Path,
    *args: str,
    lsp: bool = False,
    env: dict[str, str],
    capture: bool = False,
) -> AsyncIterator[asyncio.subprocess.Process]:
    stream = asyncio.subprocess.PIPE if lsp else asyncio.subprocess.DEVNULL
    proc = await asyncio.create_subprocess_exec(
        binary,
        *args,
        cwd=cwd,
        stdin=stream,
        stdout=asyncio.subprocess.PIPE if capture else stream,
        stderr=asyncio.subprocess.DEVNULL,
        env=env,
        start_new_session=os.name == "posix",
    )
    try:
        yield proc
        if proc.returncode != 0:
            raise RuntimeError(f"{binary.name} exited with status {proc.returncode}")
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                if os.name == "posix":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            await proc.communicate()


async def cancellable[T](job: Coroutine[Any, Any, T], cancel: Event) -> T | None:
    task = asyncio.create_task(job)
    try:
        while not task.done():
            if cancel.is_set():
                return None
            await asyncio.wait([task], timeout=0.05)
        return task.result()
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
