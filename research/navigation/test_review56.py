"""Race the first WAL writer with a pinned rollback-journal review snapshot."""

import asyncio
import json
import os
import signal
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest

from research.navigation.review_mcp import ReviewWorker
from research.navigation.test_change_impact import _commit, _git
from synapse.core.indexing import hash_source, index_workspace
from synapse.core.watch import WatchWorker
from synapse.core.workspace import data_dir_path, db_file_path, watch_journal_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX Git review")


def check_index(db: Path, mode: str, expected: bytes) -> None:
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0)) as reader:
        assert reader.execute("PRAGMA journal_mode").fetchone() == (mode,)
        assert reader.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        row = reader.execute("SELECT content_hash FROM files WHERE path='lib.py'").fetchone()
        assert row == (hash_source(expected),)


async def exercise(root: Path, store: Path, action: str) -> None:
    donor = data_dir_path(root)
    db = db_file_path(root)
    module = root / "lib.py"
    original = module.read_bytes()
    check_index(db, "delete", original)
    worker = ReviewWorker(root, "HEAD", None if action == "guarded" else donor, str(store))
    worker.command[2] = "research.navigation.test_review55"
    if action not in ("guarded", "private"):
        (store / "legacy").touch()
    pending = asyncio.create_task(worker.request(None, None, None))
    try:
        async with asyncio.timeout(45):
            while not (store / "pinned").exists() and not list(store.rglob("watch.lock")):
                if pending.done():
                    pytest.fail(await pending)
                await asyncio.sleep(0.01)
            assert (store / "pinned").exists() == (action != "guarded")
            edited = b"def f(): return 2\n"
            module.write_bytes(edited)
            start = time.monotonic()
            opening = asyncio.create_task(asyncio.to_thread(WatchWorker, root))
            # A pending exclusive lock blocks even a new reader.
            while action not in ("guarded", "private"):
                assert not opening.done()
                await asyncio.sleep(0.01)
                try:
                    with closing(sqlite3.connect(db, timeout=0)) as reader:
                        reader.execute("SELECT count(*) FROM files").fetchone()
                except sqlite3.OperationalError as error:
                    assert error.sqlite_errorcode == sqlite3.SQLITE_BUSY
                    break
            if action == "timeout":
                with pytest.raises(sqlite3.OperationalError) as failure:
                    await opening
                assert failure.value.sqlite_errorcode == sqlite3.SQLITE_BUSY
                print(f"busy_ms={(time.monotonic() - start) * 1000:.0f}")
                check_index(db, "delete", original)
                assert not watch_journal_path(root).exists()
                start = time.monotonic()
            if action == "kill":
                process = worker.process
                assert process is not None
                os.kill(process.pid, signal.SIGSTOP)
                pending.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await pending
                assert process.returncode == -signal.SIGKILL
                assert worker.closed and worker.process is None
                assert not any(path.is_dir() for path in store.iterdir())
                assert (store / "pinned").exists() and not (store / "verified").exists()
            elif action != "private":
                (store / "resume").touch()
            writer = (
                await asyncio.to_thread(WatchWorker, root) if action == "timeout" else await opening
            )
            print(f"{action=} open_ms={(time.monotonic() - start) * 1000:.0f}")
            writer.apply_batch(reindex_paths=["lib.py"], remove_paths=[])
            if action == "private":
                check_index(db, "wal", edited)
                (store / "resume").touch()
            if action != "kill":
                assert json.loads(await pending)["rejected"] == "checkout changed, restart review"
                assert (store / "verified").exists() == (action != "guarded")
            assert (
                "restart review" in json.loads(await worker.request(None, None, None))["rejected"]
            )
    finally:
        (store / "resume").touch()
        await worker.close()
        await asyncio.gather(pending, return_exceptions=True)

    assert module.read_bytes() == edited
    check_index(db, "wal", edited)
    assert _git(root, "status", "--porcelain") == b" M lib.py\n"
    start = time.monotonic()
    retry = ReviewWorker(root, "HEAD", donor, str(store))
    try:
        reply = await retry.request(None, None, None)
        assert json.loads(reply)["direct"]
        print(f"retry_ms={(time.monotonic() - start) * 1000:.0f}")
        assert await retry.request(None, None, None) == reply
    finally:
        await retry.close()
    assert not any(path.is_dir() for path in store.iterdir())


def build_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, padding: int = 120
) -> tuple[Path, Path]:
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
    for n in range(padding):
        (root / f"demo{n}.py").write_text(
            "".join(f"def f{i}_{'x' * 480}(): return {n}\n" for i in range(100))
        )
    _commit(root)
    index_workspace(root, force=True)
    print(f"donor_mib={db_file_path(root).stat().st_size / 2**20:.1f}")
    return root, store


@pytest.mark.parametrize("action", ["guarded", "private", "resume", "timeout", "kill"])
def test_first_wal_writer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str) -> None:
    root, store = build_fixture(tmp_path, monkeypatch)
    asyncio.run(exercise(root, store, action))
