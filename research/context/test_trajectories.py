"""Cross-call replay boundaries."""

import sqlite3
from pathlib import Path

import pytest

from research.context.trajectories import follow, snapshot


def test_follow_uses_a_visible_nonself_call_target() -> None:
    symbol = {"h": "a", "callees": [[None], ["a"]], "callers": [["b"]], "refs_in": [["c"]]}
    assert follow({"symbols": [symbol]}) == ("callers", 0)
    del symbol["callers"]
    assert follow({"symbols": [symbol]}) is None


def test_snapshot_is_read_only(tmp_path: Path) -> None:
    path = tmp_path / "test.db"
    sqlite3.connect(path).close()
    with snapshot(path) as index, index.read_session() as reads:
        assert reads is index.reads
        assert reads.connection.in_transaction
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            reads.connection.execute("CREATE TABLE probe(id INTEGER)")
