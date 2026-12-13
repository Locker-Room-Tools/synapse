"""Interleave a real watcher commit with a private Git review's SQLite copy."""

import json
import os
import sqlite3
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from research.navigation import review_mcp
from research.navigation.test_change_impact import _commit, _git
from synapse.core.index import SymbolIndex
from synapse.core.indexing import hash_source, index_workspace, worktrees
from synapse.core.indexing.seed_checksum import copy_verified_rows
from synapse.core.watch import ensure_watch_daemon, read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_dir_path, db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX Git review")


@pytest.mark.parametrize("pinned", [False, True], ids=["before-read", "during-copy"])
def test_watcher_commit_after_seed_stamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pinned: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "host"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    monkeypatch.delenv("SYNAPSE_SHARED_WATCH", raising=False)
    monkeypatch.delenv("SYNAPSE_WORKTREE_REUSE", raising=False)
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    module = root / "lib.py"
    module.write_text("def f(): return 1\n")
    (root / "test_lib.py").write_text("from lib import f\ndef test_f(): f()\n")
    _commit(root)
    index_workspace(root, force=True)
    donor = data_dir_path(root)
    host = SymbolIndex(db_file_path(root), read_only=True)

    def publish(value: int) -> str:
        data = f"def f(): return {value}\n".encode()
        expected = hash_source(data)
        replacement = tmp_path / "edit"
        replacement.write_bytes(data)
        replacement.replace(module)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            with host.read_session() as reads:
                if reads.all_content_hashes()["lib.py"] == expected:
                    return expected
            time.sleep(0.03)
        pytest.fail("watcher did not publish the concurrent edit")

    commits: list[str] = []
    copied: list[str] = []

    def interleave(db: sqlite3.Connection, expected: str) -> None:
        def before_statement(sql: str) -> None:
            # files is already copied. The next table still uses the donor snapshot.
            if not commits and db.in_transaction and sql.startswith("INSERT INTO main.symbols "):
                commits.append(publish(3))

        if pinned:
            db.set_trace_callback(before_statement)
        else:
            commits.append(publish(3))
        try:
            copy_verified_rows(db, expected)
            copied.append(
                db.execute("SELECT content_hash FROM main.files WHERE path='lib.py'").fetchone()[0]
            )
        finally:
            db.set_trace_callback(None)

    try:
        status = ensure_watch_daemon(root, poll_interval_s=1)
        assert status.running
        original = publish(2)
        with monkeypatch.context() as env:
            env.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "private"))
            session = review_mcp.ReviewSession(root, "HEAD", donor)
            with (
                patch.object(worktrees, "copy_verified_rows", side_effect=interleave),
                patch.object(review_mcp, "index_workspace", wraps=index_workspace) as build,
            ):
                answer = json.loads(review_mcp._reply(session, None, None, None))
                assert len(commits) == 1 and commits[0] != original
                assert copied == ([original] if pinned else [])
                build.assert_called_once_with(root, force=not pinned)
                assert answer["rejected"] == "checkout changed, restart review"
                assert session.invalidated
                assert session.index is not None
                with session.index.read_session() as reads:
                    assert reads.all_content_hashes()["lib.py"] == commits[0]
        assert read_watch_status(root).pid == status.pid
        with monkeypatch.context() as env:
            env.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "retry"))
            retry = review_mcp.ReviewSession(root, "HEAD", donor)
            assert json.loads(review_mcp._reply(retry, None, None, None))["direct"]
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
