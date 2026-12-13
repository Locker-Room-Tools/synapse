"""Incremental relation writes preserve file order and leave no stale uses."""

from pathlib import Path

import pytest

from synapse.core.index import SymbolIndex, load_repo_map
from synapse.core.indexing import index_workspace
from synapse.core.watch.worker import WatchWorker


def _snapshot(index: SymbolIndex) -> tuple[object, ...]:
    with index.read_session() as reads:
        connection = reads.connection
        return (
            connection.execute("SELECT * FROM symbols ORDER BY id").fetchall(),
            connection.execute("SELECT * FROM relations ORDER BY file_id, rowid").fetchall(),
            connection.execute(
                "SELECT * FROM python_import_facts ORDER BY file_id, kind, value"
            ).fetchall(),
            load_repo_map(reads),
        )


@pytest.mark.parametrize("watch", [False, True])
@pytest.mark.parametrize("replacement", ["first(2)", "second(1000)"])
def test_reconcile_edited_relations_matches_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watch: bool, replacement: str
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    caller = root / "caller.py"
    source = "class Example:\n    def run(self):\n        first(1)\n        second()\n"
    caller.write_text(source)
    (root / "library.py").write_text("def first(n): pass\ndef second(): pass\n")
    ts = root / "entry.ts"
    ts.write_text("export function invoke() { return runTask(1); }\n")
    assert not index_workspace(root, force=True).failed_files
    worker = WatchWorker(root)

    def verify(*changed: str, removed: tuple[str, ...] = ()) -> None:
        result = (
            worker.apply_batch(reindex_paths=changed, remove_paths=removed)
            if watch
            else index_workspace(root)
        )
        assert not result.failed_files
        assert result.indexed_files == len(changed)
        assert result.removed_files == len(removed)
        snapshot = _snapshot(worker.index)
        assert not index_workspace(root, force=True).failed_files
        assert _snapshot(worker.index) == snapshot

    with worker.index.transaction() as connection:
        rows = connection.execute(
            "SELECT DISTINCT kind FROM relations WHERE file_id='caller.py' ORDER BY kind"
        )
        assert [row[0] for row in rows] == ["contains", "references"]
        connection.executescript(
            """
            CREATE TRIGGER reject_delete BEFORE DELETE ON relations
            BEGIN SELECT RAISE(ABORT, 'unexpected relation deletion'); END;
            CREATE TRIGGER reject_insert BEFORE INSERT ON relations
            BEGIN SELECT RAISE(ABORT, 'unexpected relation insertion'); END;
            """
        )
    caller.write_text(source.replace("first(1)", replacement))
    ts.write_text("export function invoke() { return runTask(2); }\n")
    verify(caller.name, ts.name)

    caller.write_text(source.replace("        second()", "\n        return second()"))
    verify(caller.name)
    caller.write_text(source.replace("        second()\n", ""))
    verify(caller.name)
    caller.write_text("class Example:\n    def run(self): pass\n")
    verify(caller.name)
    caller.write_text("def run(): return first(1)\n")
    verify(caller.name)
    caller.rename(root / "renamed.py")
    ts.unlink()
    verify("renamed.py", removed=(caller.name, ts.name))
