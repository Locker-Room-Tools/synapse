"""Small watch batches must see every competing declaration in their own snapshot."""

import sqlite3
from pathlib import Path

import pytest

from synapse.core.index import ReadProjections, SymbolIndex, compute_repo_map, load_repo_map
from synapse.core.indexing import build_resolution_facts, index_workspace
from synapse.core.indexing.references import _incremental_facts
from synapse.core.watch.worker import WatchWorker


@pytest.mark.parametrize("legacy", [False, True])
def test_lazy_buckets_match_eager_for_nonstandard_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, legacy: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "declarations.py").write_text(
        "class A:\n    def run(self): pass\ndef run(): pass\ndef alt(): pass\ndef extra(): pass\n"
        "def nul(): pass\n"
    )
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=["declarations.py"], remove_paths=[])
    with worker.index.transaction() as connection:
        if legacy:
            connection.execute("DROP INDEX idx_resolution_exceptions")
        connection.execute("UPDATE symbols SET name='A.run' WHERE qualified_name='A.run'")
        connection.execute("UPDATE symbols SET qualified_name='B.run' WHERE name='alt'")
        connection.execute("UPDATE symbols SET qualified_name='Other::extra' WHERE name='extra'")
        connection.execute("UPDATE symbols SET qualified_name=? WHERE name='nul'", ("a.nul\0.δ",))
        reads = ReadProjections(connection)
        kinds, names = reads.symbol_resolution_facts()
        eager = build_resolution_facts(kinds=kinds, qualified_names=names)
        lazy = _incremental_facts(reads, {})
        assert len(lazy.targets_for("run")) == 3
        assert len(lazy.kinds) < len(kinds)
        for key in (
            "run",
            "alt",
            "A.run",
            "B.run",
            "extra",
            "Other::extra",
            "A",
            "absent",
            "nul",
            "δ",
            "a.nul\0.δ",
        ):
            assert lazy.exact_targets_for(key) == eager.exact_targets_for(key)
            assert lazy.targets_for(key) == eager.targets_for(key)
        assert lazy.kinds == kinds
        assert lazy.qualified_names == names


def _check_rebuild(root: Path, worker: WatchWorker, paths: list[str]) -> None:
    with worker.index.read_session() as reads:
        snapshot = [reads.file_graph(path) for path in paths]
        stored = load_repo_map(reads)
        assert stored is not None and stored == compute_repo_map(reads)
    assert not index_workspace(root, force=True).failed_files
    with worker.index.read_session() as reads:
        assert snapshot == [reads.file_graph(path) for path in paths]
        assert load_repo_map(reads) == stored


def test_small_watch_batch_reuses_map_only_when_all_graphs_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    paths = ["a.ts", "b.ts", "c.ts"]
    (root / "c.ts").write_text("export function run(){}\n")
    worker = WatchWorker(root)

    def bodies(value: int, name: str) -> None:
        (root / "a.ts").write_text(f"function a(){{\n return {value};\n}}")
        (root / "b.ts").write_text(
            f"import {{run}} from './c.js';\nfunction b(){{\n return {name}() + {value};\n}}"
        )

    bodies(1, "run")
    worker.apply_batch(reindex_paths=paths, remove_paths=[])
    with monkeypatch.context() as scoped:
        scoped.setattr(
            SymbolIndex, "symbol_resolution_facts", lambda *a, **kw: pytest.fail("eager")
        )
        scoped.setattr("synapse.core.watch.worker.refresh_repo_map", lambda *a: pytest.fail("map"))
        bodies(2, "run")
        assert worker.apply_batch(reindex_paths=paths[:2], remove_paths=[]).indexed_files == 2
    _check_rebuild(root, worker, paths)

    bodies(3, "alt")
    worker.apply_batch(reindex_paths=paths[:2], remove_paths=[])
    _check_rebuild(root, worker, paths)


def test_failed_batch_and_external_writer_discard_lookup_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    paths = ["caller.py", "original.py", "competitor.py", "other.py"]
    (root / "original.py").write_text("def run(): pass\n")
    (root / "other.py").write_text("class Other: pass\n")
    caller = root / "caller.py"
    caller.write_text("def call():\n    run(1)\n")
    competitor = root / "competitor.py"
    competitor.write_text("def alt(): pass\n")
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=paths, remove_paths=[])

    def fail_after_resolution(connection: sqlite3.Connection) -> None:
        assert (
            connection.execute("SELECT resolution FROM relations WHERE to_name='run'").fetchone()[0]
            == "ambiguous"
        )
        raise RuntimeError("roll back")

    competitor.write_text("def run(): pass\n")
    with monkeypatch.context() as scoped:
        scoped.setattr("synapse.core.watch.worker.refresh_repo_map", fail_after_resolution)
        with pytest.raises(RuntimeError, match="roll back"):
            worker.apply_batch(reindex_paths=["competitor.py"], remove_paths=[])
    competitor.write_text("def alt(): pass\n")
    caller.write_text("def call():\n    run(2)\n")
    worker.apply_batch(reindex_paths=["caller.py"], remove_paths=[])
    _check_rebuild(root, worker, paths)

    competitor.write_text("def run(): pass\n")
    WatchWorker(root).apply_batch(reindex_paths=["competitor.py"], remove_paths=[])
    caller.write_text("def call():\n    run(3)\n")
    worker.apply_batch(reindex_paths=["caller.py"], remove_paths=[])
    _check_rebuild(root, worker, paths)


def test_watch_resolution_uses_name_and_exception_indexes(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "runner.py").write_text("def run(): return invoke() + call()\n")
    (root / "library.cpp").write_text("class Library { public: int call() { return 1; } };\n")
    (root / "other.ts").write_text("export function invoke() {return 1;}\n")
    worker = WatchWorker(root)
    paths = ["runner.py", "library.cpp", "other.ts"]
    assert worker.apply_batch(reindex_paths=paths, remove_paths=[]).indexed_files == 3
    with worker.index.read_session() as reads:
        statements: list[str] = []
        reads.connection.set_trace_callback(statements.append)
        exceptions = list(reads.resolution_candidates())
        assert reads.reference_source_files(["invoke", "call"]) == {"runner.py"}
        reads.connection.set_trace_callback(None)
        assert any(row[2] == "Library::call" for row in exceptions)
        for sql, index in zip(
            statements, ["idx_resolution_exceptions", "idx_relations_to_name"], strict=True
        ):
            plan = reads.connection.execute("EXPLAIN QUERY PLAN " + sql).fetchall()
            assert any(index in row["detail"] for row in plan)

    (root / "other.ts").write_text("export function call() {return 2;}\n")
    assert worker.apply_batch(reindex_paths=["other.ts"], remove_paths=[]).indexed_files == 1
    _check_rebuild(root, worker, paths)
