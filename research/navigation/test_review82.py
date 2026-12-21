"""Compare immediate, initial-wait and retry-wait starts without signaling the last edit."""

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Literal
from unittest.mock import AsyncMock, Mock, patch

import pytest

from research.navigation.review_mcp import ReviewWorker
from research.navigation.test_review81 import (
    FINAL,
    _burst,
    _check_clean,
    _check_host,
    _fixture,
    _open,
)
from synapse.core.workspace import data_dir_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX Git review")
RETRY_PAIRS = int(os.getenv("SYNAPSE_REVIEW_090_03_PAIRS", "0"))
PAIRS = RETRY_PAIRS or int(os.getenv("SYNAPSE_REVIEW82_PAIRS", "0"))
WaitOn = Literal["initial", "retry", "never"]
DRIFT = "checkout changed, restart review"
SCHEDULES = [(-1, 0), (1000, 1000), (250, 1000), (50, 1000), (0, 1000), (50, 3000)]


async def _quiet(module: Path) -> None:
    stamp = module.stat().st_mtime_ns
    since = time.monotonic()
    stop = since + 1.5
    while time.monotonic() < min(stop, since + 0.15):
        await asyncio.sleep(0.01)
        current = module.stat().st_mtime_ns
        if current != stamp:
            stamp = current
            since = time.monotonic()


async def _trial(
    root: Path, store: Path, interval: int, duration: int, wait_on: WaitOn
) -> tuple[str, str] | None:
    start = time.monotonic()
    writing = (
        asyncio.create_task(asyncio.to_thread(_burst, root, interval, start, duration))
        if interval >= 0
        else None
    )
    attempts = []
    worker = None
    result = None
    outcome = "exhausted"
    try:
        async with asyncio.timeout(12):
            for phase in ("initial", "retry"):
                if phase == wait_on:
                    await _quiet(root / "lib.py")
                launched = time.monotonic()
                worker = ReviewWorker(root, "HEAD", data_dir_path(root), str(store))
                worker.command[2] = "research.navigation.test_review81"
                first = await worker.request(None, None, None)
                received = time.monotonic()
                stats = json.loads((Path(worker.store.name) / "stats").read_text())
                attempts.append(
                    dict(stats, ms=(received - start) * 1000, launch_ms=(launched - start) * 1000)
                )
                page = json.loads(first)
                if "rejected" not in page:
                    outcome = "answered"
                    break
                assert page["rejected"] == DRIFT
                await worker.close()

        # Only the scorer learns when the last write occurred.
        delays, edited = await writing if writing else ([], None)
        if outcome == "answered":
            assert worker is not None
            cached = await worker.request(None, None, None)
            if cached != first:
                assert edited is not None and json.loads(cached)["rejected"] == DRIFT
                outcome = "superseded"
            else:
                assert edited is None or received >= edited
                result = first, await _open(worker, first)
                outcome = "final"
        if interval < 0:
            assert outcome == "final" and len(attempts) == 1
        print(
            "start82",
            json.dumps(
                dict(
                    interval=interval,
                    duration=duration,
                    wait=wait_on == "initial",
                    wait_on=wait_on,
                    outcome=outcome,
                    launch_ms=attempts[0]["launch_ms"],
                    attempts=attempts,
                    writer=delays,
                    after_ms=(received - edited) * 1000 if edited and result else None,
                )
            ),
        )
        return result
    finally:
        if worker is not None:
            await worker.close()
        if writing is not None:
            await writing
        assert not any(store.iterdir())


@pytest.mark.parametrize("padding", [40, 120] if PAIRS else [0])
def test_review_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, padding: int) -> None:
    assert PAIRS >= 0
    root, store, writer = _fixture(tmp_path, monkeypatch, padding)
    arms: tuple[WaitOn, WaitOn] = ("initial", "retry") if RETRY_PAIRS else ("never", "initial")
    for interval, duration in SCHEDULES if PAIRS else [(-1, 0), (50, 1000)]:
        for n in range(PAIRS or 1):
            for wait_on in arms if n % 2 == 0 else reversed(arms):
                (root / "lib.py").write_bytes(FINAL if interval < 0 else b"def f(): return 3\n")
                writer.apply_batch(reindex_paths=["lib.py"], remove_paths=[])
                result = asyncio.run(_trial(root, store, interval, duration, wait_on))
                if result:
                    _check_clean(root, store, monkeypatch, *result)
                _check_host(root, writer)


@pytest.mark.parametrize("padding", [40, 120] if PAIRS else [0])
def test_writer_control(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, padding: int) -> None:
    root, _, writer = _fixture(tmp_path, monkeypatch, padding)
    for interval, duration in SCHEDULES[1:] if PAIRS else [(50, 100)]:
        (root / "lib.py").write_text("def f(): return 3\n")
        writer.apply_batch(reindex_paths=["lib.py"], remove_paths=[])
        delays, _ = _burst(root, interval, time.monotonic(), duration)
        _check_host(root, writer)
        print("control82", json.dumps(dict(interval=interval, duration=duration, writer=delays)))


@pytest.mark.parametrize(
    ("edits", "expected"), [([], 0.15), ([10], 0.25), (list(range(5, 151, 5)), 1.5)]
)
def test_quiet_window(edits: list[int], expected: float) -> None:
    module = Mock(spec=Path)
    module.stat.return_value.st_mtime_ns = 0
    elapsed = 0.0

    async def advance(seconds: float) -> None:
        nonlocal elapsed
        elapsed += seconds
        assert elapsed < 1.52
        tick = round(elapsed * 100)
        if tick in edits:
            module.stat.return_value.st_mtime_ns = tick

    with patch(f"{__name__}.time") as clock, patch.object(asyncio, "sleep", advance):
        clock.monotonic.side_effect = lambda: elapsed
        asyncio.run(_quiet(module))
    assert expected <= elapsed <= expected + 0.011


def test_cancel_before_launch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, store, writer = _fixture(tmp_path, monkeypatch, 0)
    (root / "lib.py").write_bytes(FINAL)
    writer.apply_batch(reindex_paths=["lib.py"], remove_paths=[])

    async def cancel() -> None:
        task = asyncio.create_task(_trial(root, store, -1, 0, "initial"))
        await asyncio.sleep(0)
        assert not any(store.iterdir())
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel())
    _check_host(root, writer)


def test_cancel_after_drift(tmp_path: Path) -> None:
    store = tmp_path / "private"
    store.mkdir()
    worker = AsyncMock(spec=ReviewWorker)
    worker.store = Mock(name="store")
    worker.store.name = str(tmp_path)
    worker.request.return_value = json.dumps({"rejected": DRIFT})
    worker.command = ["python", "-m", "worker"]
    (tmp_path / "stats").write_text("{}")

    async def cancel() -> None:
        waiting = asyncio.Event()

        async def hold(module: Path) -> None:
            worker.close.assert_awaited_once()
            waiting.set()
            await asyncio.Event().wait()

        with (
            patch(f"{__name__}.ReviewWorker", return_value=worker) as spawn,
            patch(f"{__name__}._quiet", hold),
        ):
            task = asyncio.create_task(_trial(tmp_path, store, -1, 0, "retry"))
            await asyncio.wait_for(waiting.wait(), timeout=2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            spawn.assert_called_once()

    asyncio.run(cancel())
