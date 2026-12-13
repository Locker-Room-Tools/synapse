"""Measure private donor capture and replace a host database around that boundary."""

import asyncio
import json
import os
import shutil
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation import review_mcp, review_worker
from research.navigation.test_review56 import build_fixture, check_index
from synapse.core.indexing import copy_workspace_seed, index_workspace
from synapse.core.watch import WatchWorker
from synapse.core.workspace import data_dir_path, db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX Git review")


def test_quiet_first_reply(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, store = build_fixture(tmp_path, monkeypatch)
    donor = data_dir_path(root)
    db = db_file_path(root)
    module = root / "lib.py"
    original = module.read_bytes()
    module.write_text("def f(): return 2\n")

    async def first(candidate: Path | None) -> str:
        start = time.monotonic()
        worker = review_mcp.ReviewWorker(root, "HEAD", candidate, str(store))
        try:
            answer = await worker.request(None, None, None)
            print(f"reuse={bool(candidate)} first_ms={(time.monotonic() - start) * 1000:.0f}")
            assert json.loads(answer)["direct"]
            assert await worker.request(None, None, None) == answer
            return answer
        finally:
            await worker.close()
            assert not list(store.iterdir())

    reply = asyncio.run(first(donor))
    assert asyncio.run(first(None)) == reply
    with monkeypatch.context() as env:
        env.setenv("SYNAPSE_DATA_DIR", str(store))
        with patch.object(review_mcp, "index_workspace", wraps=index_workspace) as build:
            start = time.monotonic()
            snapshot = review_worker._private_donor(str(donor), store)
            assert snapshot is not None
            print(f"capture_ms={(time.monotonic() - start) * 1000:.1f}")
            session = review_mcp.ReviewSession(root, "HEAD", snapshot)
            assert review_mcp._reply(session, None, None, None) == reply
            build.assert_called_once_with(root, force=False)
    check_index(db, "delete", original)


def test_replace_before_and_after_capture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, store = build_fixture(tmp_path, monkeypatch, padding=0)
    donor = data_dir_path(root)
    db = db_file_path(root)
    replacement = tmp_path / "replacement"
    shutil.copyfile(db, replacement)
    with closing(sqlite3.connect(db)) as host:
        assert host.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",)

    def replace_before_clone(source: Path, target: Path) -> bool:
        if source == db:
            replacement.replace(db)
        return False

    with patch.object(review_worker, "clone_snapshot", replace_before_clone):
        assert review_worker._private_donor(str(donor), store) is None
        assert not replacement.exists()

    with (
        patch.object(review_worker, "clone_snapshot", return_value=False),
        patch.object(review_worker, "_MAX_COPY_BYTES", db.stat().st_size),
    ):
        assert review_worker._private_donor(str(donor), tmp_path / "limited") is None

    with patch.object(review_worker, "clone_snapshot", return_value=False):
        snapshot = review_worker._private_donor(str(donor), tmp_path / "retry")
    assert snapshot is not None
    shutil.copyfile(db, replacement)
    replacement.replace(db)
    with closing(sqlite3.connect(db, timeout=0)) as host:
        host.execute("BEGIN EXCLUSIVE")
        assert copy_workspace_seed(root, snapshot, tmp_path / "target")
    check_index(db, "delete", (root / "lib.py").read_bytes())


def test_sidecars_and_certification(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, store = build_fixture(tmp_path, monkeypatch, padding=0)
    donor = data_dir_path(root)
    db = db_file_path(root)
    with closing(sqlite3.connect(db)) as host:
        host.execute("BEGIN IMMEDIATE")
        host.execute("DELETE FROM files")
        assert Path(f"{db}-journal").exists()
        assert review_worker._private_donor(str(donor), store) is None
        host.rollback()
        assert host.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",)
        host.execute("BEGIN")
        host.execute("SELECT COUNT(*) FROM files").fetchone()
        edit = b"def f(): return 3\n"
        (root / "lib.py").write_bytes(edit)
        WatchWorker(root).apply_batch(reindex_paths=["lib.py"], remove_paths=[])
        host.rollback()
        assert Path(f"{db}-wal").stat().st_size > 0
        snapshot = review_worker._private_donor(str(donor), store)
        assert snapshot is not None
        assert not (snapshot / (db.name + "-shm")).exists()
        target = tmp_path / "target"
        assert copy_workspace_seed(root, snapshot, target)
        check_index(snapshot / db.name, "wal", edit)
        check_index(db, "wal", edit)
        with closing(sqlite3.connect(snapshot / db.name)) as private:
            private.execute("DELETE FROM files")
            private.commit()
        assert not copy_workspace_seed(root, snapshot, tmp_path / "invalid")
        check_index(db, "wal", edit)
