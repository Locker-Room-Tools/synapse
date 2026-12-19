"""Paired first useful Git review replies across a one-second edit burst."""

import asyncio
import json
import os
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest

from research.navigation import review_mcp, review_worker
from research.navigation.test_change_impact import _commit, _git
from research.navigation.test_review56 import build_fixture, check_index
from synapse.core.indexing import copy_workspace_seed
from synapse.core.indexing.branches import clone_snapshot
from synapse.core.watch import WatchWorker
from synapse.core.workspace import data_dir_path, db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX Git review")
PAIRS = int(os.getenv("SYNAPSE_REVIEW81_PAIRS", "0"))
FINAL = b"def f(): return 2\n"


def _instrument() -> None:
    import resource

    if not sys.argv[4]:
        os.environ["SYNAPSE_WORKTREE_REUSE"] = "0"
    stats: dict[str, int | float] = {"clones": 0, "reused": 0}
    capture = review_worker._private_donor

    def cloning(source: Path, target: Path) -> bool:
        ok = clone_snapshot(source, target)
        stats["clones"] += int(ok)
        return ok

    def staging(directory: str, store: Path) -> Path | None:
        start = time.monotonic()
        result = capture(directory, store)
        stats["capture_ms"] = (time.monotonic() - start) * 1000
        stats["captured"] = int(result is not None)
        stats["bytes"] = sum(p.stat().st_size for p in (store / "donor").rglob("*") if p.is_file())
        return result

    def verify(root: Path, donor: Path, target: Path) -> bool:
        ok = copy_workspace_seed(root, donor, target)
        stats["reused"] = int(ok)
        return ok

    def measured(
        session: review_mcp.ReviewSession,
        page: str | None,
        snapshot: str | None,
        selectors: list[str] | None,
    ) -> str:
        result = review_mcp._reply(session, page, snapshot, selectors)
        if "cpu_ms" not in stats:
            usage = resource.getrusage(resource.RUSAGE_SELF)
            git = resource.getrusage(resource.RUSAGE_CHILDREN)
            stats["cpu_ms"] = sum(u.ru_utime + u.ru_stime for u in (usage, git)) * 1000
            stats["rss_mib"] = usage.ru_maxrss / (2**20 if sys.platform == "darwin" else 1024)
            if sys.platform == "linux":
                for line in Path("/proc/self/status").read_text().splitlines():
                    if line.startswith("VmHWM:"):
                        stats["rss_mib"] = int(line.split()[1]) / 1024
            (Path(sys.argv[3]) / "stats").write_text(json.dumps(stats))
        return result

    with (
        patch.object(review_worker, "clone_snapshot", cloning),
        patch.object(review_worker, "_private_donor", staging),
        patch.object(review_mcp, "copy_workspace_seed", verify),
        patch.object(review_worker, "_reply", measured),
    ):
        review_worker.main()


def _burst(
    root: Path, interval: int, start: float, duration_ms: int = 1000
) -> tuple[list[float], float]:
    writer = WatchWorker(root)
    delays = []
    with closing(sqlite3.connect(db_file_path(root), timeout=0)) as host:
        i = 0
        while True:
            i += 1
            if interval:
                time.sleep(max(0, start + i * interval / 1000 - time.monotonic()))
            last = (
                i * interval >= duration_ms
                if interval
                else time.monotonic() >= start + duration_ms / 1000
            )
            tick = time.monotonic()
            (root / "lib.py").write_bytes(FINAL if last else f"def f(): return {i + 3}\n".encode())
            edited = time.monotonic()
            writer.apply_batch(reindex_paths=["lib.py"], remove_paths=[])
            mode = "TRUNCATE" if i % 2 == 0 else "PASSIVE"
            busy, frames, done = host.execute(f"PRAGMA wal_checkpoint({mode})").fetchone()
            assert not busy and frames == done
            delays.append((time.monotonic() - tick) * 1000)
            if last:
                return delays, edited


def _fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, padding: int
) -> tuple[Path, Path, WatchWorker]:
    root, store = build_fixture(tmp_path.resolve(), monkeypatch, padding)
    (root / "test_lib.py").write_text(
        "from lib import f\ndef test_f(): f()\ndef helper(): f()\ndef test_chain(): helper()\n"
    )
    _commit(root)
    module = root / "lib.py"
    module.write_text("def f(): return 9\n")
    _git(root, "add", "lib.py")
    (root / "new.py").write_text("def new(): return 42\n")
    writer = WatchWorker(root)
    writer.apply_batch(reindex_paths=["new.py", "test_lib.py"], remove_paths=[])
    return root, store, writer


async def _open(worker: review_mcp.ReviewWorker, first: str) -> str:
    page = json.loads(first)
    assert page["direct"] == [[0, [["test_f", 2, 0]]]]
    assert page["indirect"] == [[0, [["test_chain", 4, 0], ["helper", 3, 0]]]]
    opened = await worker.request(None, page["snapshot"], ["0", "1"])
    rows = json.loads(opened)["rows"]
    assert rows[0]["source"]["before"]["lines"] == [[1, "def f(): return 1\n"]]
    assert rows[0]["source"]["after"]["lines"] == [[1, FINAL.decode()]]
    assert rows[1]["source"]["after"]["lines"] == [[1, "def new(): return 42\n"]]
    return opened


def _check_clean(
    root: Path, store: Path, monkeypatch: pytest.MonkeyPatch, first: str, opened: str
) -> None:
    with TemporaryDirectory(dir=store) as temp, monkeypatch.context() as control:
        control.setenv("SYNAPSE_DATA_DIR", temp)
        session = review_mcp.ReviewSession(root, "HEAD", None)
        assert review_mcp._reply(session, None, None, None) == first
        snap = json.loads(first)["snapshot"]
        assert review_mcp._reply(session, None, snap, ["0", "1"]) == opened


def _check_host(root: Path, writer: WatchWorker) -> None:
    db = db_file_path(root)
    module = root / "lib.py"
    check_index(db, "wal", FINAL)
    assert module.read_bytes() == FINAL
    assert _git(root, "status", "--porcelain") == b"MM lib.py\n?? new.py\n"
    module.write_text("def f(): return 0\n")
    writer.apply_batch(reindex_paths=["lib.py"], remove_paths=[])
    check_index(db, "wal", module.read_bytes())


async def _trial(root: Path, store: Path, interval: int, reuse: bool) -> tuple[str, str]:
    start = time.monotonic()
    writing = (
        None
        if interval < 0
        else asyncio.create_task(asyncio.to_thread(_burst, root, interval, start))
    )
    attempts = []
    for _ in range(2):
        worker = review_mcp.ReviewWorker(
            root, "HEAD", data_dir_path(root) if reuse else None, str(store)
        )
        worker.command[2] = "research.navigation.test_review81"
        try:
            first = await worker.request(None, None, None)
            elapsed = (time.monotonic() - start) * 1000
            stats = json.loads((Path(worker.store.name) / "stats").read_text())
            attempts.append(dict(stats, ms=elapsed))
            if writing is not None:
                await writing
            if "rejected" in json.loads(first):
                assert json.loads(first)["rejected"] == "checkout changed, restart review"
                continue
            cached = await worker.request(None, None, None)
            if cached != first:
                assert writing is not None and len(attempts) == 1
                assert json.loads(cached)["rejected"] == "checkout changed, restart review"
                attempts[-1]["superseded"] = True
                continue
            opened = await _open(worker, first)
            break
        finally:
            await worker.close()
            assert not any(store.iterdir())
            if writing is not None:
                await writing
    else:
        pytest.fail("No useful answer after the burst")
    if reuse and interval < 0:
        assert attempts[0]["reused"]
    assert reuse or all(a["bytes"] == 0 and not a["reused"] for a in attempts)
    print(
        "trial",
        json.dumps(
            dict(
                interval=interval,
                reuse=reuse,
                attempts=attempts,
                writer=writing.result()[0] if writing else [],
            )
        ),
    )
    return first, opened


@pytest.mark.parametrize("padding", [40, 120] if PAIRS else [0])
def test_review_burst(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, padding: int) -> None:
    root, store, writer = _fixture(tmp_path, monkeypatch, padding)
    module = root / "lib.py"
    db = db_file_path(root)
    for interval in [-1, 1000, 250, 50, 0] if PAIRS else [-1, 50]:
        if PAIRS and interval >= 0:
            module.write_bytes(b"def f(): return 3\n")
            writer.apply_batch(reindex_paths=["lib.py"], remove_paths=[])
            baseline, _ = _burst(root, interval, time.monotonic())
            check_index(db, "wal", FINAL)
            print("control", json.dumps(dict(interval=interval, writer=baseline)))
        for n in range(PAIRS or 1):
            for reuse in (True, False) if n % 2 == 0 else (False, True):
                module.write_bytes(FINAL if interval < 0 else b"def f(): return 3\n")
                writer.apply_batch(reindex_paths=["lib.py"], remove_paths=[])
                first, opened = asyncio.run(_trial(root, store, interval, reuse))
                if reuse:
                    _check_clean(root, store, monkeypatch, first, opened)
                _check_host(root, writer)


if __name__ == "__main__":
    _instrument()
