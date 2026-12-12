"""Concurrency limits for foreground watchers sharing one process."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from synapse.core.watch import WatchStatus, run_watch_foreground
from synapse.core.watch.reconcile import PollingSweep
from synapse.core.workspace import watch_lock_path


def test_parallel_sweeps_are_bounded_and_a_waiting_root_can_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    roots = [tmp_path / str(i) for i in range(4)]
    for root in roots:
        root.mkdir()
    slots = threading.BoundedSemaphore(2)
    both_active = threading.Barrier(3)
    release = threading.Event()
    queued_stop = threading.Event()
    scans: list[Path] = []

    def scan(_sweep: PollingSweep, root: Path) -> None:
        scans.append(root)
        if root in roots[:2]:
            both_active.wait(timeout=5)
            assert release.wait(5)

    def start(root: Path, stop: threading.Event | None = None) -> WatchStatus:
        return run_watch_foreground(root, once=True, stop_event=stop, work_slots=slots)

    monkeypatch.setattr(PollingSweep, "poll", scan)
    with ThreadPoolExecutor(4) as pool:
        running = [pool.submit(start, root) for root in roots[:2]]
        try:
            both_active.wait(timeout=5)
            queued = pool.submit(start, roots[2], queued_stop)
            remaining = pool.submit(start, roots[3])
            deadline = time.monotonic() + 3
            while not watch_lock_path(roots[2]).exists():
                assert time.monotonic() < deadline
                time.sleep(0.01)
            queued_stop.set()
            assert queued.result(timeout=2).needs_reconcile
            assert not watch_lock_path(roots[2]).exists()
            assert set(scans) == set(roots[:2])
        finally:
            release.set()
        for result in [*running, remaining]:
            assert result.result(timeout=5).last_full_sweep_ts
    assert len(scans) == 3 and roots[3] in scans


def test_failed_sweep_returns_its_slot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    slots = threading.BoundedSemaphore(1)

    def fail(_sweep: PollingSweep, _root: Path) -> None:
        raise OSError("scan failed")

    monkeypatch.setattr(PollingSweep, "poll", fail)
    with pytest.raises(OSError, match="scan failed"):
        run_watch_foreground(tmp_path, once=True, work_slots=slots)
    assert slots.acquire(blocking=False)
    assert not watch_lock_path(tmp_path).exists()


def test_one_extra_startup_scan_cannot_bypass_the_limit_after_readiness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slots = threading.BoundedSemaphore(2)
    startup = threading.BoundedSemaphore(1)
    first, queued = tmp_path / "first", tmp_path / "queued"
    first.mkdir()
    queued.mkdir()
    entered, finish = threading.Event(), threading.Event()
    stop_first, stop_queued = threading.Event(), threading.Event()
    second_poll = threading.Event()

    def scan(_sweep: PollingSweep, root: Path) -> None:
        assert root == first
        if entered.is_set():
            second_poll.set()
            stop_first.set()
        else:
            entered.set()
            assert finish.wait(5)

    def start(root: Path, stop: threading.Event) -> WatchStatus:
        return run_watch_foreground(
            root, poll_interval_s=1, stop_event=stop, work_slots=slots, startup_slot=startup
        )

    monkeypatch.setattr(PollingSweep, "poll", scan)
    with ThreadPoolExecutor(2) as pool, slots, slots:
        active = pool.submit(start, first, stop_first)
        try:
            assert entered.wait(3)
            assert not startup.acquire(blocking=False)
            waiting = pool.submit(start, queued, stop_queued)
            deadline = time.monotonic() + 3
            while not watch_lock_path(queued).exists():
                assert time.monotonic() < deadline
                time.sleep(0.01)
            stop_queued.set()
            assert waiting.result(timeout=2).needs_reconcile
            finish.set()
            assert startup.acquire(timeout=2)
            startup.release()
            assert not second_poll.wait(1.4)
            slots.release()
            try:
                assert second_poll.wait(2)
                assert active.result(timeout=2).last_full_sweep_ts
            finally:
                assert slots.acquire(timeout=2)
        finally:
            finish.set()
            stop_queued.set()
            stop_first.set()
