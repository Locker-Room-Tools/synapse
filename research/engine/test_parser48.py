"""Cross-batch safety checks for the single-threaded watcher replay."""

import gc
import sys
import weakref
from pathlib import Path
from unittest.mock import patch

import pytest
from tree_sitter import Parser

from research.engine.dapper48 import GRAMMAR, MINIMAL, WINDOW, branch, errors
from research.engine.parser48 import TTL, Trial
from synapse.core.indexing import hash_source, index_workspace, parse_source
from synapse.core.watch import worker


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    directory = (tmp_path / "project").resolve()
    directory.mkdir()
    (directory / "a.py").write_text("def f(): return 0\n")
    index_workspace(directory, force=True)
    return directory


def update(trial: Trial, data: str, name: str = "a.py") -> None:
    (trial.root / name).write_text(data)
    result = trial.worker(trial.root).apply_batch(reindex_paths=[name], remove_paths=[])
    assert result.indexed_files == 1


def test_across_workers_recovery_and_delete(root: Path) -> None:
    trial = Trial(root, 2, verify=True)
    update(trial, "def f(): return 'é'\r\n")
    update(trial, "def g(): return 2\n", "b.py")
    update(trial, "def f(): return g()\n")
    assert trial.hits == 1
    assert list(trial.pool) == [root / "b.py", root / "a.py"]
    update(trial, "def f(:")
    assert root / "a.py" not in trial.pool
    update(trial, "def f(): return 3\n")
    assert trial.hits == 1
    (root / "a.py").rename(root / "renamed.py")
    result = trial.worker(root).apply_batch(reindex_paths=["renamed.py"], remove_paths=["a.py"])
    assert result.removed_files == 1
    assert not trial.pool


@pytest.mark.skipif(sys.implementation.name != "cpython", reason="checks reference counting")
def test_eviction_does_not_wait_for_cycle_collection(root: Path) -> None:
    trial = Trial(root, 1)
    enabled = gc.isenabled()
    gc.disable()
    try:
        update(trial, "def f(): return 1\n")
        old = weakref.ref(trial.pool[root / "a.py"])
        update(trial, "def g(): return 2\n", "b.py")
        assert old() is None
    finally:
        if enabled:
            gc.enable()


def test_rollback_drops_staged_tree(root: Path) -> None:
    trial = Trial(root, 1, verify=True)
    update(trial, "def f(): return 1\n")
    with (
        patch.object(worker, "reconcile_affected_references", side_effect=RuntimeError("abort")),
        pytest.raises(RuntimeError, match="abort"),
    ):
        update(trial, "def f(): return 2\n")
    assert trial.hits == 1
    assert not trial.pool
    update(trial, "def f(): return 2\n")
    assert trial.hits == 1


def test_idle_and_rebuild_drop_unchanged_sources(root: Path) -> None:
    trial = Trial(root, 1, verify=True)
    update(trial, "def f(): return 1\n")
    trial.last -= TTL
    trial.expire()
    assert not trial.pool
    update(trial, "def f(): return 2\n")
    index_workspace(root, force=True)
    update(trial, "def f(): return 3\n")
    assert not trial.hits


def test_previous_hash_even_with_unchanged_stamp(root: Path) -> None:
    trial = Trial(root, 1, verify=True)
    update(trial, "def f(): return 1\n")
    recent = trial.pool[root / "a.py"]
    assert recent.entry
    path, grammar, _, data, tree = recent.entry
    recent.entry = path, grammar, hash_source(b"stale"), data, tree
    update(trial, "def f(): return 2\n")
    assert not trial.hits


@pytest.mark.parametrize("limit", ["MAX_NODES", "MAX_BYTES"])
def test_total_retention_budget(root: Path, limit: str) -> None:
    trial = Trial(root, 2, verify=True)
    update(trial, "def f(): return 1\n")
    entry = trial.pool[root / "a.py"].entry
    assert entry
    cap = len(entry[3]) if limit == "MAX_BYTES" else entry[4].root_node.descendant_count
    with patch("research.engine.parser48." + limit, cap):
        update(trial, "def g(): return 1\n", "b.py")
    assert list(trial.pool) == [root / "b.py"]


def test_directive_splitting_an_argument() -> None:
    parser = Parser(GRAMMAR)
    assert errors(parser.parse(MINIMAL).root_node) == [(1, b"1")]
    for data in [b"f(1+2);", b"f(1);", b"f(\n#if X\n1+2\n#else\n1\n#endif\n);"]:
        assert not parser.parse(data).root_node.has_error
    data = b"class C { void M() { f(" + WINDOW + b"\r\n); } }"
    for enabled in (False, True):
        control = branch(data, enabled)
        assert not parser.parse(control).root_node.has_error
        assert parse_source(Path("C.cs"), "csharp", data) == parse_source(
            Path("C.cs"), "csharp", control
        )


def test_conditional_invocation_does_not_prove_an_active_branch(root: Path) -> None:
    path = root / "C.cs"
    source = "class C { int Get()=>1; void f(int n){} void M(){f(1\n#if X\n + Get()\n#endif\n);} }"
    for code, expected in [(source, 1), (source.replace("\n#if X\n + Get()\n#endif\n", ""), 0)]:
        path.write_text(code)
        index_workspace(root, force=True)
        with worker.WatchWorker(root).index.transaction() as db:
            count = db.execute("""
                SELECT count(*) FROM relations
                WHERE from_symbol_id LIKE '%:C.M:%' AND to_symbol_id LIKE '%:C.Get:%'
                AND resolution='scoped' AND usage_kind='invocation'
            """).fetchone()[0]
            assert count == expected
