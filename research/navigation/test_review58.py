"""Measure private capture against a separate WAL writer and checkpointer."""

import json
import multiprocessing
import os
import sqlite3
import time
from contextlib import closing
from multiprocessing.connection import Connection
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest

from research.navigation import review_mcp, review_worker
from research.navigation.test_review56 import build_fixture, check_index
from synapse.core.indexing import copy_workspace_seed, index_workspace
from synapse.core.indexing.branches import clone_snapshot
from synapse.core.watch import WatchWorker
from synapse.core.workspace import data_dir_path, db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX Git review")


def _churn(root: Path, pipe: Connection) -> None:
    worker = WatchWorker(root)
    with closing(sqlite3.connect(db_file_path(root), timeout=0)) as host:
        assert host.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",)
        count = 0
        while True:
            count += 1
            edit = f"def f(): return {count + 1}\n".encode()
            (root / "lib.py").write_bytes(edit)
            worker.apply_batch(reindex_paths=["lib.py"], remove_paths=[])
            mode = "TRUNCATE" if count % 2 == 0 else "PASSIVE"
            busy, frames, done = host.execute(f"PRAGMA wal_checkpoint({mode})").fetchone()
            assert not busy and frames == done
            if count == 1:
                pipe.send("ready")
            if pipe.poll():
                pipe.recv()
                pipe.send((count, edit))
                return


def _measure(root: Path, store: Path, *, physical: bool, attempts: int) -> int:
    donor = data_dir_path(root)
    db = db_file_path(root)
    times = []
    copied = clones = captured = reused = 0

    def clone(source: Path, target: Path) -> bool:
        nonlocal clones
        if not physical and clone_snapshot(source, target):
            clones += int(source == db)
            return True
        return False

    with patch.object(review_worker, "clone_snapshot", clone):
        for _ in range(attempts):
            with TemporaryDirectory(dir=store) as temp:
                stage = Path(temp)
                start = time.monotonic()
                snapshot = review_worker._private_donor(str(donor), stage)
                times.append((time.monotonic() - start) * 1000)
                copied += sum(p.stat().st_size for p in stage.rglob("*") if p.is_file())
                if snapshot:
                    captured += 1
                    reused += copy_workspace_seed(root, snapshot, stage / "target")
    print(
        f"physical={physical} attempts={attempts} clones={clones} captured={captured} "
        f"reused={reused} median_ms={median(times):.2f} staged_mib={copied / 2**20:.1f}"
    )
    return reused


def test_checkpoint_churn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, store = build_fixture(tmp_path, monkeypatch, padding=40)
    context = multiprocessing.get_context("spawn")
    parent, child = context.Pipe()
    writer = context.Process(target=_churn, args=(root, child))
    writer.start()
    child.close()
    try:
        assert parent.poll(30) and parent.recv() == "ready"
        _measure(root, store, physical=False, attempts=12)
        _measure(root, store, physical=True, attempts=12)
        parent.send("stop")
        assert parent.poll(30)
        count, edit = parent.recv()
        print(f"commits={count}")
        writer.join(30)
        assert writer.exitcode == 0
    finally:
        if writer.is_alive():
            writer.kill()
            writer.join()
        parent.close()
    check_index(db_file_path(root), "wal", edit)
    assert _measure(root, store, physical=True, attempts=3) == 3
    assert _measure(root, store, physical=False, attempts=3) == 3


def test_growing_wal_respects_copy_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, store = build_fixture(tmp_path, monkeypatch, padding=0)
    donor = data_dir_path(root)
    wal = Path(f"{db_file_path(root)}-wal")
    wal.write_bytes(b"first")
    limit = sum(info[2] for info in review_worker._seed_files(donor).values())

    def grow(source: Path, target: Path) -> bool:
        if source == wal:
            with wal.open("ab") as file:
                file.write(b"more")
        return False

    monkeypatch.setattr(review_worker, "_MAX_COPY_BYTES", limit)
    monkeypatch.setattr(review_worker, "clone_snapshot", grow)
    candidate = review_worker._private_donor(str(donor), store)
    assert candidate is None
    assert sum(p.stat().st_size for p in store.rglob("*") if p.is_file()) <= limit
    assert wal.read_bytes() == b"firstmore"
    (root / "lib.py").write_text("def f(): return 2\n")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(store))
    session = review_mcp.ReviewSession(root, "HEAD", candidate)
    with patch.object(review_mcp, "index_workspace", wraps=index_workspace) as build:
        assert json.loads(review_mcp._reply(session, None, None, None))["direct"]
        build.assert_called_once_with(root, force=True)
