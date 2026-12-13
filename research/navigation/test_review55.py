"""Cancel or finish a full SQLite backup after a real watch commit."""

import asyncio
import json
import os
import sqlite3
import sys
import time
from collections.abc import Callable
from contextlib import closing
from functools import partial
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation import review_mcp, review_worker
from research.navigation.test_change_impact import _commit, _git
from synapse.core.indexing import hash_source, index_workspace
from synapse.core.watch import WatchWorker
from synapse.core.workspace import data_dir_path, db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX Git review")


class PausedBackup(sqlite3.Connection):
    def backup(
        self,
        target: sqlite3.Connection,
        *,
        pages: int = -1,
        progress: Callable[[int, int, int], object] | None = None,
        name: str = "main",
        sleep: float = 0.25,
    ) -> None:
        store = Path(sys.argv[3]).parent

        def pause(status: int, remaining: int, total: int) -> None:
            if progress:
                progress(status, remaining, total)
            if remaining == total - 1 and remaining > 0:
                (store / "pinned").touch()
                while not (store / "resume").exists():
                    time.sleep(0.01)

        super().backup(target, pages=1, progress=pause, name=name, sleep=sleep)


async def exercise(root: Path, store: Path, cancel: bool) -> None:
    donor = data_dir_path(root)
    worker = review_mcp.ReviewWorker(root, "HEAD", donor, str(store))
    worker.command[2] = "research.navigation.test_review55"
    pending = asyncio.create_task(worker.request(None, None, None))
    try:
        async with asyncio.timeout(30):
            while not (store / "pinned").exists():
                if pending.done():
                    pytest.fail(await pending)
                await asyncio.sleep(0.01)
            (root / "lib.py").write_text("def f(): return 2\n")
            WatchWorker(root).apply_batch(reindex_paths=["lib.py"], remove_paths=[])
            with closing(sqlite3.connect(db_file_path(root), timeout=0)) as reader:
                row = reader.execute(
                    "SELECT content_hash FROM files WHERE path='lib.py'"
                ).fetchone()
                assert row == (hash_source((root / "lib.py").read_bytes()),)
            if cancel:
                process = worker.process
                assert process is not None
                with closing(sqlite3.connect(db_file_path(root), timeout=0)) as writer:
                    writer.execute("BEGIN IMMEDIATE")
                    pending.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await pending
                    assert worker.closed and process.returncode is not None
                    writer.rollback()
                assert (
                    "restart review"
                    in json.loads(await worker.request(None, None, None))["rejected"]
                )
            else:
                (store / "resume").touch()
                assert json.loads(await pending)["rejected"] == "checkout changed, restart review"
                assert (store / "verified").exists()
    finally:
        (store / "resume").touch()
        await worker.close()
        await asyncio.gather(pending, return_exceptions=True)

    assert not any(path.is_dir() for path in store.iterdir())
    start = time.monotonic()
    retry = review_mcp.ReviewWorker(root, "HEAD", donor, str(store))
    try:
        assert json.loads(await retry.request(None, None, None))["direct"]
        print(f"{cancel=} retry_ms={(time.monotonic() - start) * 1000:.0f}")
    finally:
        await retry.close()


@pytest.mark.parametrize("cancel", [True, False])
def test_review_during_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancel: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "host"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    monkeypatch.delenv("SYNAPSE_WORKTREE_REUSE", raising=False)
    root = tmp_path / "repo"
    store = tmp_path / "private"
    root.mkdir()
    store.mkdir()
    _git(root, "init", "-q")
    (root / "lib.py").write_text("def f(): return 1\n")
    (root / "test_lib.py").write_text("from lib import f\ndef test_f(): f()\n")
    _commit(root)
    index_workspace(root, force=True)
    with closing(sqlite3.connect(db_file_path(root))) as host:
        assert host.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",)
    asyncio.run(exercise(root, store, cancel))


if __name__ == "__main__":

    def seed(root: Path, donor: Path, target: Path) -> bool:
        from synapse.core.indexing import copy_workspace_seed

        if not copy_workspace_seed(root, donor, target):
            return False
        (Path(sys.argv[3]).parent / "verified").touch()
        return True

    if (Path(sys.argv[3]).parent / "legacy").exists():
        review_worker._private_donor = lambda directory, store: Path(directory)

    with (
        patch.object(sqlite3, "connect", partial(sqlite3.connect, factory=PausedBackup)),
        patch.object(review_mcp, "copy_workspace_seed", seed),
    ):
        review_worker.main()
