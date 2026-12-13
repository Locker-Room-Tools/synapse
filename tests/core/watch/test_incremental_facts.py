"""Small watch batches must see every competing declaration in their own snapshot."""

import sqlite3
from collections.abc import Mapping
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.core.index import ReadProjections, SymbolIndex, compute_repo_map, load_repo_map
from synapse.core.indexing import build_resolution_facts, index_workspace
from synapse.core.indexing.import_facts import ImportFacts
from synapse.core.indexing.references import _incremental_facts
from synapse.core.models import SourceFile
from synapse.core.watch.worker import WatchWorker
from synapse.core.workspace import read_metadata


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("preload", [(), ("A.run", "alt", "nul", "missing")])
def test_lazy_buckets_match_eager_for_nonstandard_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, legacy: bool, preload: tuple[str, ...]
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
        lazy = _incremental_facts(reads, {}, preload)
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

    def fail_after_resolution(connection: sqlite3.Connection, **kwargs: object) -> None:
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


def _typescript_bridge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, WatchWorker, list[str], str]:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    (root / "app").mkdir(parents=True)
    (root / "lib").mkdir()
    paths = ["app/client.ts", "lib/lib.ts"]
    target = root / paths[0]
    source = "import {run} from '../lib/lib.js';\nfunction go(){ run(); }\n"
    target.write_text(source)
    (root / paths[1]).write_text("export function run(){}\n")
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=paths, remove_paths=[])
    return root, worker, paths, source


def test_single_file_edit_preserves_map_inputs_across_byte_shifts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, worker, paths, source = _typescript_bridge(tmp_path, monkeypatch)
    target = root / paths[0]
    (root / paths[1]).write_text(
        "export function run(){}\n" + "".join(f"class C{i} {{}}\n" for i in range(200))
    )
    worker.apply_batch(reindex_paths=paths[1:], remove_paths=[])
    edited = source.replace("run();", "trace(); run();")
    for content in (edited, edited + "export function main(){}\n", source):
        target.write_text(content)
        with monkeypatch.context() as scoped:
            scoped.setattr(
                "synapse.core.watch.worker.refresh_repo_map",
                lambda *args, **kwargs: pytest.fail("unexpected full map refresh"),
            )
            worker.apply_batch(reindex_paths=paths[:1], remove_paths=[])
        _check_rebuild(root, worker, paths)
        with worker.index.read_session() as reads:
            stored = load_repo_map(reads)
            assert stored and stored.bridges[0].examples == ("app/client.ts:2",)
            assert any(e.name == "main" for e in stored.entrypoints) == ("main" in content)


def test_map_snapshot_ignores_only_untrusted_call_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, worker, paths, source = _typescript_bridge(tmp_path, monkeypatch)
    path = paths[0]
    target = root / path
    target.write_text(source.replace("run();", "foo(); run();"))
    worker.apply_batch(reindex_paths=[path], remove_paths=[])
    with worker.index.read_session() as reads:
        before = reads.map_file_graph(path)
        assert any(row["to_name"] == "foo" for row in reads.file_graph(path)[1])
        assert all(row["to_name"] != "foo" for row in before[1])
        assert any(row["resolution"] == "scoped" for row in before[1])

    target.write_text(source.replace("run();", "bar(); run();"))
    with monkeypatch.context() as scoped:
        for name in ("refresh_repo_map", "refresh_isolated_file_map"):
            scoped.setattr(
                "synapse.core.watch.worker." + name,
                lambda *args, **kwargs: pytest.fail("unnecessary map work"),
            )
        worker.apply_batch(reindex_paths=[path], remove_paths=[])
    with worker.index.read_session() as reads:
        assert before == reads.map_file_graph(path)
        assert any(row["to_name"] == "bar" for row in reads.file_graph(path)[1])
    _check_rebuild(root, worker, paths)


def test_isolated_edits_reuse_only_unaffected_entrypoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, worker, paths, source = _typescript_bridge(tmp_path, monkeypatch)
    target = root / paths[0]
    (root / paths[1]).write_text(
        "export function run(){}\n" + "".join(f"class C{i} {{}}\n" for i in range(200))
    )
    worker.apply_batch(reindex_paths=paths[1:], remove_paths=[])
    with monkeypatch.context() as scoped:
        scoped.setattr(
            "synapse.core.index.repo_map._entrypoint_candidates",
            lambda *args: pytest.fail("unrelated file cannot change the entrypoints"),
        )
        target.write_text(source + "function auxiliary(){}\n")
        worker.apply_batch(reindex_paths=paths[:1], remove_paths=[])
    _check_rebuild(root, worker, paths)
    for name in ("Main", "auxiliary"):
        target.write_text(source + f"function {name}(){{}}\n")
        worker.apply_batch(reindex_paths=paths[:1], remove_paths=[])
        _check_rebuild(root, worker, paths)
        with worker.index.read_session() as reads:
            stored = load_repo_map(reads)
            assert stored and any(e.name == "Main" for e in stored.entrypoints) == (name == "Main")


def test_same_line_call_multiplicity_updates_bridges_and_degrees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, worker, paths, source = _typescript_bridge(tmp_path, monkeypatch)
    (root / paths[0]).write_text(source.replace("run();", "run(); run();"))
    worker.apply_batch(reindex_paths=paths[:1], remove_paths=[])
    _check_rebuild(root, worker, paths)
    with worker.index.read_session() as reads:
        stored = load_repo_map(reads)
        assert stored and stored.bridges[0].references == 2
        assert any(
            anchor.name == "run" and anchor.trusted_in == 2
            for area in stored.areas
            for anchor in area.anchors
        )


def test_reordered_same_line_methods_can_break_a_fallback_pool_tie(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, worker, paths, _ = _typescript_bridge(tmp_path, monkeypatch)
    target = root / paths[0]
    # With 199 classes only one of the tied methods fits in the declaration pool.
    (root / paths[1]).write_text("".join(f"class C{i} {{}}\n" for i in range(197)))
    target.write_text("class A { go() {} } class B { go() {} }")
    worker.apply_batch(reindex_paths=paths, remove_paths=[])
    target.write_text("class B { go() {} } class A { go() {} }")
    worker.apply_batch(reindex_paths=paths[:1], remove_paths=[])
    _check_rebuild(root, worker, paths)


def test_local_declarations_reuse_bridges_but_refresh_anchors_and_entrypoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, worker, paths, source = _typescript_bridge(tmp_path, monkeypatch)
    target = root / paths[0]
    with worker.index.read_session() as reads:
        original = load_repo_map(reads)
        assert original and original.bridges

    for suffix in ("export function main(n: number){ return n ? main(n - 1) : 0; }\n", ""):
        target.write_text(source + suffix)
        with monkeypatch.context() as scoped:
            scoped.setattr(
                ReadProjections, "cross_file_reference_counts", lambda *_: pytest.fail("bridges")
            )
            worker.apply_batch(reindex_paths=paths[:1], remove_paths=[])
        _check_rebuild(root, worker, paths)
        with worker.index.read_session() as reads:
            stored = load_repo_map(reads)
            assert stored and stored.bridges == original.bridges
            assert bool(suffix) == any(item.name == "main" for item in stored.entrypoints)
            assert (stored == original) == (not suffix)


def test_bridge_examples_move_and_dangling_incoming_rows_block_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, worker, paths, source = _typescript_bridge(tmp_path, monkeypatch)
    (root / paths[0]).write_text("\n" + source)
    worker.apply_batch(reindex_paths=paths[:1], remove_paths=[])
    _check_rebuild(root, worker, paths)
    with worker.index.transaction() as connection:
        reads = ReadProjections(connection)
        stored = load_repo_map(reads)
        assert stored and stored.bridges[0].examples == ("app/client.ts:3",)
        path = paths[1]
        before = reads.file_graph(path)
        # Simulate a missing endpoint without rewriting its caller's reference.
        connection.execute("DELETE FROM symbols WHERE file_id = ?", [path])
        after = reads.file_graph(path)
        assert not reads.bridge_inputs_unchanged(path, before, after)
        assert not reads.bridge_inputs_unchanged(path, after, before)


def test_import_only_bridge_changes_on_watch_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    (root / "app").mkdir(parents=True)
    (root / "lib").mkdir()
    paths = ["app/client.py", "lib/store.py"]
    (root / paths[0]).write_text("import lib.store\n")
    (root / paths[1]).write_text("class Store: pass\n")
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=paths, remove_paths=[])
    with worker.index.read_session() as reads:
        original = load_repo_map(reads)
        assert original and original.bridges[0].imports == 1
    (root / paths[0]).write_text("import lib.missing\n")
    worker.apply_batch(reindex_paths=paths[:1], remove_paths=[])
    _check_rebuild(root, worker, paths)
    with worker.index.read_session() as reads:
        updated = load_repo_map(reads)
        assert updated and not updated.bridges


def test_retarget_keeps_bridge_but_changes_trusted_anchor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, worker, paths, source = _typescript_bridge(tmp_path, monkeypatch)
    (root / paths[1]).write_text("export function run(){}\nexport function stop(){}\n")
    worker.apply_batch(reindex_paths=paths, remove_paths=[])
    with worker.index.read_session() as reads:
        original = load_repo_map(reads)
        assert original and original.bridges
    (root / paths[0]).write_text(source.replace("run", "stop"))
    with monkeypatch.context() as scoped:
        scoped.setattr(
            ReadProjections, "cross_file_reference_counts", lambda *_: pytest.fail("bridges")
        )
        result = worker.apply_batch(reindex_paths=paths[:1], remove_paths=[])
        assert result.indexed_files == 1
    _check_rebuild(root, worker, paths)
    with worker.index.read_session() as reads:
        stored = load_repo_map(reads)
        assert stored and stored.bridges == original.bridges
        anchors = [anchor for area in stored.areas if area.path == "lib" for anchor in area.anchors]
        assert [(a.name, a.trusted_in) for a in anchors] == [("stop", 1)]


def test_retarget_to_other_file_moves_bridge_with_unchanged_imports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, worker, paths, source = _typescript_bridge(tmp_path, monkeypatch)
    paths.append("other/other.ts")
    (root / "other").mkdir()
    (root / paths[2]).write_text("export function stop(){}\n")
    source = "import {stop} from '../other/other.js';\n" + source
    (root / paths[0]).write_text(source)
    worker.apply_batch(reindex_paths=paths, remove_paths=[])
    with worker.index.read_session() as reads:
        original = load_repo_map(reads)
        assert original and original.bridges[0].to_area == "lib"
    (root / paths[0]).write_text(source.replace("run();", "stop();"))
    worker.apply_batch(reindex_paths=paths[:1], remove_paths=[])
    _check_rebuild(root, worker, paths)
    with worker.index.read_session() as reads:
        stored = load_repo_map(reads)
        assert stored and stored.bridges[0].to_area == "other"
        assert stored.bridges[0].examples == ("app/client.ts:3",)


def test_csharp_watch_rechecks_unchanged_callers_after_signature_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    paths = ["Hub.cs", "Sink.cs", "Other.cs"]
    (root / paths[0]).write_text("class Hub { void Run(Sink sink) { sink?.Save(1); } }")
    (root / paths[1]).write_text("class Sink { public void Save(int n) {} }")
    (root / paths[2]).write_text("class Other { public void Save(int n) {} }")
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=paths, remove_paths=[])
    save = next(s for s in worker.index.get_definition("Save") if s.qualified_name == "Sink.Save")
    assert len(worker.index.get_references(save.id)) == 1
    for parameters, expected in [("int x, int y", 0), ("int x", 1)]:
        (root / paths[1]).write_text(f"class Sink {{ public void Save({parameters}) {{}} }}")
        worker.apply_batch(reindex_paths=[paths[1]], remove_paths=[])
        assert len(worker.index.get_references(save.id)) == expected
        _check_rebuild(root, worker, paths)


def test_csharp_watch_rechecks_overrides_when_base_overloads_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    paths = ["Root.cs", "Child.cs"]
    (root / paths[1]).write_text("""
        class Child : Root {
            public override void Walk(string name) {}
            void Run(string value) { Walk(value); }
        }
    """)
    worker = WatchWorker(root)
    for step, extra in enumerate(["", "public virtual void Walk(object other) {}", ""]):
        (root / paths[0]).write_text(
            "class Root { public virtual void Walk(string name) {} " + extra + " }"
        )
        worker.apply_batch(reindex_paths=paths if step == 0 else paths[:1], remove_paths=[])
        target = next(
            s for s in worker.index.get_definition("Walk") if s.qualified_name == "Child.Walk"
        )
        assert len(worker.index.get_references(target.id)) == (0 if extra else 1)
        _check_rebuild(root, worker, paths)


@pytest.mark.parametrize(
    ("filename", "source"),
    [
        (
            "lib.py",
            "class Alpha:\n    def save(self): pass\n"
            "class Bravo:\n    def save(self): pass\n"
            "def run(item: TYPE):\n    item.save()\n",
        ),
        (
            "Lib.cs",
            "class Alpha { public void save() {} }\n"
            "class Bravo { public void save() {} }\n"
            "class Use { void Run(TYPE item) { item.save(); } }\n",
        ),
    ],
)
def test_watch_updates_receiver_binding_at_unchanged_offsets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str, source: str
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    path = root / filename
    path.write_text(source.replace("TYPE", "Alpha"))
    assert not index_workspace(root, force=True).failed_files
    worker = WatchWorker(root)
    for name in ("Bravo", "Alpha"):
        path.write_text(source.replace("TYPE", name))
        result = worker.apply_batch(reindex_paths=[filename], remove_paths=[])
        assert result.indexed_files == 1 and not result.failed_files
        with worker.index.read_session() as reads:
            symbols, relations = reads.file_graph(filename)
        (target,) = [s for s in symbols if s["qualified_name"] == f"{name}.save"]
        (call,) = [
            r for r in relations if r["to_name"] == "save" and r["usage_kind"] == "invocation"
        ]
        assert call["to_symbol_id"] == target["id"]
        _check_rebuild(root, worker, [filename])


def test_isolated_add_and_rename_preserve_the_graph_and_refresh_entrypoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    (root / "app").mkdir(parents=True)
    (root / "lib").mkdir()
    paths = ["app/client.py", "lib/types.py"]
    (root / paths[0]).write_text("import lib.pending\ndef isolated(): return isolated()\n")
    # Classes fill the declaration pool so an isolated function cannot displace an anchor.
    (root / paths[1]).write_text("".join(f"class C{i}: pass\n" for i in range(200)))
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=paths, remove_paths=[])
    paths.append("lib/isolated.py")
    for name in ("main", "renamed"):
        (root / paths[-1]).write_text(f"def {name}(): pass\n")
        with monkeypatch.context() as scoped:
            scoped.setattr(
                "synapse.core.watch.worker.refresh_repo_map",
                lambda *args, **kwargs: pytest.fail("unexpected full map refresh"),
            )
            worker.apply_batch(reindex_paths=paths[-1:], remove_paths=[])
        _check_rebuild(root, worker, paths)
        with worker.index.read_session() as reads:
            stored = load_repo_map(reads)
            assert stored and stored.areas[0].path == "lib"
            assert bool(stored.entrypoints) == (name == "main")

    # A higher-priority declaration can change anchors with no reference edits.
    (root / paths[-1]).write_text("class A: pass\n")
    worker.apply_batch(reindex_paths=paths[-1:], remove_paths=[])
    _check_rebuild(root, worker, paths)

    # An empty new file can complete a previously unresolved import.
    paths.append("lib/pending.py")
    (root / paths[-1]).write_text("")
    worker.apply_batch(reindex_paths=paths[-1:], remove_paths=[])
    _check_rebuild(root, worker, paths)
    with worker.index.read_session() as reads:
        stored = load_repo_map(reads)
        assert stored and stored.bridges[0].imports == 1

    # A new area changes the partition even without any additional declarations.
    paths.append("empty.py")
    (root / paths[-1]).write_text("")
    worker.apply_batch(reindex_paths=paths[-1:], remove_paths=[])
    _check_rebuild(root, worker, paths)


def test_prefetch_batches_names_including_missing_and_still_loads_aliases(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "decl.py").write_text("def first(): pass\ndef last(): pass\ndef alias(): pass\n")
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=["decl.py"], remove_paths=[])
    with worker.index.read_session() as reads:
        names = ["first", "last", "first", *(f"missing{i}" for i in range(999))]
        kinds, qualified = reads.symbol_resolution_facts()
        eager = build_resolution_facts(kinds=kinds, qualified_names=qualified)
        statements: list[str] = []
        reads.connection.set_trace_callback(statements.append)
        facts = _incremental_facts(reads, {}, names)
        for name in names:
            assert facts.targets_for(name) == eager.targets_for(name)
        assert "alias" not in facts.exact_qualified
        assert facts.targets_for("alias") == eager.targets_for("alias")
        reads.connection.set_trace_callback(None)
        queries = [s for s in statements if "FROM symbols WHERE name IN" in s]
        assert len(queries) == 4  # Three batches and one on-demand alias.
        for sql in queries:
            plan = reads.connection.execute("EXPLAIN QUERY PLAN " + sql)
            assert any("SEARCH symbols" in row["detail"] for row in plan)


def test_watch_uses_one_post_write_file_listing_for_mixed_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "a.py").write_text("def first(): pass\n")
    (root / "b.ts").write_text("export function old(){}")
    (root / "c.py").write_text("def last(): pass\n")
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=["a.py", "b.ts", "c.py"], remove_paths=[])
    (root / "a.py").write_text("def first(): return last()\n")
    (root / "b.ts").unlink()
    (root / "c.py").rename(root / "d.py")
    captured: list[list[str]] = []
    original = ReadProjections.list_indexed_files

    def track(reads: ReadProjections) -> list[SourceFile]:
        result = original(reads)
        captured.append([f.path for f in result])
        return result

    with monkeypatch.context() as scoped:
        scoped.setattr(ReadProjections, "list_indexed_files", track)
        result = worker.apply_batch(reindex_paths=["a.py", "b.ts", "d.py"], remove_paths=["c.py"])
    assert (result.indexed_files, result.removed_files) == (2, 2)
    assert captured == [["a.py", "d.py"]]
    metadata = read_metadata(root)
    assert metadata and metadata.languages == ["python"]
    _check_rebuild(root, worker, ["a.py", "d.py"])


def test_sparse_file_view_caches_hits_and_misses_only_in_its_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, worker, paths, _ = _typescript_bridge(tmp_path, monkeypatch)
    with worker.index.transaction() as connection:
        connection.execute("BEGIN IMMEDIATE")
        reads = ReadProjections(connection)
        expected = reads.indexed_files_by_path()
        traced: list[str] = []
        connection.set_trace_callback(traced.append)
        files = reads.batch_files()
        assert len(files) == 2
        assert list(files) == paths
        assert files.languages() == ["typescript"]
        for _ in range(2):
            assert files[paths[0]] == expected[paths[0]]
            assert "missing.py" not in files
        assert sum("SELECT * FROM files WHERE path" in sql for sql in traced) == 2
        assert not any("SELECT * FROM files ORDER" in sql for sql in traced)
        # Once the point lookup budget runs out, use just one bulk read.
        assert dict(files) == expected
        assert "missing.py" not in files
        assert files.languages() == ["typescript"]
        assert sum("SELECT * FROM files ORDER" in sql for sql in traced) == 1
        connection.set_trace_callback(None)

    (root / "missing.py").write_text("def added(): pass\n")
    (root / paths[0]).unlink()
    WatchWorker(root).apply_batch(reindex_paths=["missing.py"], remove_paths=paths[:1])
    with worker.index.read_session() as reads:
        current = reads.batch_files()
        assert paths[0] not in current
        assert current["missing.py"].language == "python"
        assert current.languages() == ["python", "typescript"]
        assert dict(current) == reads.indexed_files_by_path()


@pytest.mark.parametrize("filename", ["lib/f.py", "lib/f.go", "lib/f.ts"])
def test_warm_edit_avoids_loading_unrelated_file_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    (root / "lib").mkdir(parents=True)
    target = root / filename
    source = {
        ".py": "def f(): return 1\n",
        ".go": "package lib\nfunc F() int { return 1 }\n",
        ".ts": "export function f() { return 1; }\n",
    }[target.suffix]
    target.write_text(source)
    (root / "unrelated.go").write_text("package other\nfunc Other() {}\n")
    paths = [filename, "unrelated.go"]
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=paths, remove_paths=[])
    target.write_text(source.replace("1", "2"))
    traced: list[str] = []
    original = ReadProjections.batch_files

    def trace(reads: ReadProjections, *, eager: bool = False) -> Mapping[str, SourceFile]:
        reads.connection.set_trace_callback(traced.append)
        return original(reads, eager=eager)

    with monkeypatch.context() as scoped:
        scoped.setattr(ReadProjections, "batch_files", trace)
        worker.apply_batch(reindex_paths=[filename], remove_paths=[])
    queries = [sql for sql in traced if sql.startswith("SELECT * FROM files")]
    assert queries and all("WHERE path =" in sql and "unrelated.go" not in sql for sql in queries)
    _check_rebuild(root, worker, paths)


@pytest.mark.parametrize("watch", [False, True])
def test_competing_python_class_invalidates_annotated_calls_in_other_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watch: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "source.py").write_text("class Sink:\n    def save(self): pass\n")
    (root / "client.py").write_text("def run(s: Sink):\n    s.save()\n")
    other = root / "other.py"
    index_workspace(root, force=True)
    worker = WatchWorker(root)

    def verify(expected: str) -> None:
        with worker.index.read_session() as reads:
            calls = [
                row["resolution"]
                for row in reads.file_graph("client.py")[1]
                if row["to_name"] == "save"
            ]
            assert calls == [expected]

    verify("exact")
    for added in (True, False):
        if added:
            other.write_text("class Sink: pass\n")
        else:
            other.unlink()
        if watch:
            worker.apply_batch(
                reindex_paths=[other.name] if added else [],
                remove_paths=[] if added else [other.name],
            )
        else:
            index_workspace(root)
        verify("unique-name" if added else "exact")
        _check_rebuild(root, worker, ["source.py", "client.py", "other.py"])


@pytest.mark.parametrize("watch", [False, True])
def test_receiver_changes_follow_the_type_lookup_across_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watch: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    client = root / "client.py"
    client.write_text("def run(s: Sink):\n    s.save()\n")
    (root / "source.py").write_text("class Sink:\n    def save(self): pass\n")
    other = root / "Other.cs"
    other.write_text("class Unrelated {}")
    index_workspace(root, force=True)
    worker = WatchWorker(root)

    def update(path: Path, text: str, expected: str) -> None:
        path.write_text(text)
        if watch:
            worker.apply_batch(reindex_paths=[path.name], remove_paths=[])
        else:
            index_workspace(root)
        with worker.index.read_session() as reads:
            calls = [
                row["resolution"]
                for row in reads.file_graph(client.name)[1]
                if row["to_name"] == "save"
            ]
            assert calls == [expected]
        _check_rebuild(root, worker, [client.name, "source.py", other.name])

    update(other, "class Sink {}", "unique-name")
    update(other, "class Unrelated {}", "exact")
    update(client, "def run(s: Missing):\n    s.save()\n", "unique-name")
    update(other, "class Missing { public void save() {} }", "exact")


@pytest.mark.parametrize("watch", [False, True])
@pytest.mark.parametrize(
    ("filename", "library", "client", "extra"),
    [
        ("lib.py", "def save(): pass\n", "def run(): save()\n", "def another(): pass\n"),
        (
            "Lib.cs",
            "class Sink { public static void Save() {} }\n",
            "class Client { void Run() { Sink.Save(); } }\n",
            "class Another {}\n",
        ),
    ],
)
def test_unrelated_declaration_skips_unchanged_callers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    watch: bool,
    filename: str,
    library: str,
    client: str,
    extra: str,
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    source = root / filename
    caller = root / ("client" + source.suffix)
    source.write_text(library)
    caller.write_text(client)
    index_workspace(root, force=True)
    worker = WatchWorker(root)
    for text in (library + extra, library):
        source.write_text(text)
        with patch("synapse.core.indexing.references.parse_source") as parse:
            if watch:
                worker.apply_batch(reindex_paths=[filename], remove_paths=[])
            else:
                index_workspace(root)
            parse.assert_not_called()
        _check_rebuild(root, worker, [filename, caller.name])


def test_indirect_input_round_trip_and_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    client = root / "client.py"
    source = root / "source.py"
    name = "Sink" * 50
    original = f"class {name}:\n    def save(self): pass\n"
    source.write_text(original)
    client.write_text(f"def run(s: {name}):\n    s.save()\n")
    index_workspace(root, force=True)
    worker = WatchWorker(root)

    with worker.index.read_session() as reads:
        inputs = ImportFacts(reads.connection)
        keys = inputs.values(client.name, "dep:resolution")
        assert len(keys) == 1 and len(next(iter(keys))) < len(name)
        assert not inputs.resolution_dependents({"save"})
        statements: list[str] = []
        reads.connection.set_trace_callback(statements.append)
        names = {f"x{i}" for i in range(500)} | {name}
        assert inputs.resolution_dependents(names) == {client.name}
        reads.connection.set_trace_callback(None)
        assert len(statements) == 2
        plan = reads.connection.execute("EXPLAIN QUERY PLAN " + statements[-1])
        assert any("idx_resolution_inputs" in row["detail"] for row in plan)

    for extra, expected in [(f"class {name}: pass\n", "unique-name"), ("", "exact")]:
        source.write_text(original + extra)
        worker.apply_batch(reindex_paths=[source.name], remove_paths=[])
        with worker.index.read_session() as reads:
            calls = [
                row["resolution"]
                for row in reads.file_graph(client.name)[1]
                if row["to_name"] == "save"
            ]
            assert calls == [expected]

    client.write_text("def run(): pass\n")
    worker.apply_batch(reindex_paths=[client.name], remove_paths=[])
    with worker.index.read_session() as reads:
        assert not ImportFacts(reads.connection).resolution_dependents({name})
    _check_rebuild(root, worker, [client.name, source.name])


@pytest.mark.parametrize("watch", [False, True])
def test_csharp_missing_member_becomes_callable_and_disappears(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watch: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    client = root / "Client.cs"
    source = root / "Source.cs"
    client.write_text("class Client { void Run(Sink s) { s.Save(); } }")
    source.write_text("class Sink {}")
    index_workspace(root, force=True)
    worker = WatchWorker(root)
    for name, expected in [("Save", "exact"), ("Send", "unresolved")]:
        source.write_text(f"class Sink {{ public void {name}() {{}} }}")
        if watch:
            worker.apply_batch(reindex_paths=[source.name], remove_paths=[])
        else:
            index_workspace(root)
        with worker.index.read_session() as reads:
            calls = [
                row["resolution"]
                for row in reads.file_graph(client.name)[1]
                if row["to_name"] == "Save"
            ]
            assert calls == [expected]
        _check_rebuild(root, worker, [client.name, source.name])
