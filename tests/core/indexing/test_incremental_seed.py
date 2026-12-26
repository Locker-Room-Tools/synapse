"""Contract checks for advancing a clean worktree checksum across ordinary edits."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.core.index import PENDING_REFRESH_KEY, SymbolIndex
from synapse.core.indexing import index_workspace, seed_checksum, worktrees
from synapse.core.watch import WatchWorker
from synapse.core.watch.reconcile import build_reconcile_batch, reconcile_workspace
from synapse.core.workspace import data_dir_path, db_file_path
from tests.core.indexing.test_worktrees import _link, _rows


@pytest.fixture
def main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("SYNAPSE_WORKTREE_REUSE", raising=False)
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    root = tmp_path / "source"
    root.mkdir()
    (root / ".git").mkdir()
    (root / "lib.py").write_text("def helper(): return 'removed_payload'\n")
    (root / "caller.py").write_text("from lib import helper\n\ndef caller(): helper()\n")
    (root / "still.py").write_text("def still(): return 42\n")
    assert index_workspace(root).indexed_files == 3
    return root


def _stamp(main: Path) -> Path:
    return data_dir_path(main) / "worktree-seed.json"


def _linked(main: Path, name: str = "topic") -> Path:
    target = shutil.copytree(main, main.parent / name, ignore=shutil.ignore_patterns(".git"))
    _link(main, target)
    return target


def _verify(main: Path) -> None:
    stamp = json.loads(_stamp(main).read_text())
    assert stamp["logical"] == seed_checksum.initial_checksum(db_file_path(main))
    assert "sha256" not in stamp


def _edit(main: Path) -> None:
    (main / "lib.py").write_text("def renamed(): return 1\n")
    WatchWorker(main).apply_batch(reindex_paths=["lib.py"], remove_paths=[])


def test_dirty_set_includes_unchanged_callers_and_skips_unrelated_files(main: Path) -> None:
    with (
        patch.object(worktrees, "_digest", side_effect=AssertionError),
        patch.object(worktrees, "initial_checksum", side_effect=AssertionError),
        patch.object(seed_checksum, "_sum", wraps=seed_checksum._sum) as checksum,
    ):
        _edit(main)
        assert [call.args[1] for call in checksum.call_args_list] == [{"lib.py", "caller.py"}] * 2
    _verify(main)
    linked = _linked(main)
    assert index_workspace(linked).skipped_files == 3
    assert b"removed_payload" not in db_file_path(linked).read_bytes()
    copied = _rows(linked)
    assert index_workspace(linked, force=True).indexed_files == 3
    assert _rows(linked) == copied == _rows(main)


def test_multiple_batches_and_divergent_target(main: Path) -> None:
    _edit(main)
    (main / "caller.py").write_text("from lib import renamed\n\ndef caller(): renamed()\n")
    (main / "new.py").write_text("def new(): pass\n")
    assert index_workspace(main).indexed_files == 2
    _verify(main)
    (main / "still.py").unlink()
    WatchWorker(main).apply_batch(reindex_paths=[], remove_paths=["still.py"])
    _verify(main)
    linked = _linked(main)
    (linked / "new.py").write_text("def changed(): pass\n")
    stats = index_workspace(linked)
    assert (stats.indexed_files, stats.skipped_files) == (1, 2)
    copied = _rows(linked)
    index_workspace(linked, force=True)
    assert _rows(linked) == copied


@pytest.mark.parametrize(
    "damage",
    [
        "DELETE FROM relations",
        "DELETE FROM python_import_facts",
        "UPDATE symbols SET source='bad'",
        "UPDATE index_meta SET value='bad' WHERE key='repo_map'",
        "UPDATE files SET content_hash='bad'",
        "UPDATE files SET path=x'ff' WHERE path='still.py'",
        "PRAGMA user_version=1",
    ],
)
def test_wal_damage_rejects_incremental_copy(main: Path, damage: str) -> None:
    _edit(main)
    _verify(main)
    linked = _linked(main)
    db = db_file_path(main)
    with closing(sqlite3.connect(db)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute(damage)
        writer.commit()
        assert db.with_name("index.sqlite-wal").stat().st_size > 0
        assert index_workspace(linked).indexed_files == 3
    rebuilt = _rows(linked)
    index_workspace(linked, force=True)
    assert _rows(linked) == rebuilt


@pytest.mark.parametrize("affected", ["caller.py", "still.py"])
def test_damage_before_a_legitimate_edit_is_not_recertified(main: Path, affected: str) -> None:
    with closing(sqlite3.connect(db_file_path(main))) as conn:
        conn.execute("UPDATE symbols SET source='poisoned' WHERE file_id=?", (affected,))
        conn.commit()
    _edit(main)
    linked = _linked(main)
    assert index_workspace(linked).indexed_files == 3
    assert b"poisoned" not in db_file_path(linked).read_bytes()


def test_rollback_and_failure_to_publish(main: Path) -> None:
    before = _stamp(main).read_bytes()
    with (
        patch.object(worktrees, "update_checksum", side_effect=KeyboardInterrupt),
        pytest.raises(KeyboardInterrupt),
    ):
        _edit(main)
    assert _stamp(main).read_bytes() == before
    assert b"removed_payload" in db_file_path(main).read_bytes()
    with patch.object(worktrees, "atomic_write_text", side_effect=OSError("no space")):
        _edit(main)
    assert _stamp(main).read_bytes() == before
    assert index_workspace(_linked(main)).indexed_files == 3


def test_pending_writer_is_invisible_to_a_worktree(main: Path) -> None:
    _edit(main)
    linked = _linked(main)
    with closing(sqlite3.connect(db_file_path(main))) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM relations")
        assert index_workspace(linked).skipped_files == 3
        conn.rollback()
    assert _rows(linked) == _rows(main)


def test_legacy_physical_stamp_remains_usable_until_first_write(main: Path) -> None:
    stamp = json.loads(_stamp(main).read_text())
    del stamp["logical"]
    _stamp(main).write_text(json.dumps(stamp))
    assert index_workspace(_linked(main)).skipped_files == 3
    _edit(main)
    assert index_workspace(_linked(main, "second")).indexed_files == 3


def test_disabled_batch_never_becomes_a_new_baseline(
    main: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _edit(main)
    before = _stamp(main).read_bytes()
    with monkeypatch.context() as disabled:
        disabled.setenv("SYNAPSE_WORKTREE_REUSE", "0")
        (main / "still.py").write_text("def changed(): pass\n")
        assert index_workspace(main).indexed_files == 1
        assert _stamp(main).read_bytes() == before
    (main / "lib.py").write_text("def new_name(): return 42\n")
    assert index_workspace(main).indexed_files == 1
    assert index_workspace(_linked(main)).indexed_files == 3


def test_unavailable_checksum_does_not_break_index_or_watch(main: Path) -> None:
    with patch.object(worktrees, "initial_checksum", side_effect=sqlite3.OperationalError):
        assert index_workspace(main, force=True).indexed_files == 3
    assert "logical" not in json.loads(_stamp(main).read_text())
    _edit(main)
    assert index_workspace(_linked(main)).indexed_files == 3


def test_fts_is_rebuilt_from_verified_rows(main: Path) -> None:
    _edit(main)
    with closing(sqlite3.connect(db_file_path(main))) as conn:
        conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES('delete-all')")
        conn.commit()
        assert conn.execute(
            "SELECT COUNT(*) FROM symbols_fts WHERE symbols_fts MATCH 'renamed'"
        ).fetchone() == (0,)
    linked = _linked(main)
    assert index_workspace(linked).skipped_files == 3
    with closing(sqlite3.connect(db_file_path(linked))) as conn:
        assert conn.execute(
            "SELECT count(*) FROM symbols_fts WHERE symbols_fts MATCH 'renamed'"
        ).fetchone() == (1,)


def test_revisited_typescript_caller_only_needs_hash_when_rows_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SYNAPSE_WORKTREE_REUSE", raising=False)
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    root = tmp_path / "source"
    root.mkdir()
    (root / ".git").mkdir()
    lib = root / "lib.ts"
    lib.write_text("export function helper() { return 1; }\n")
    (root / "caller.ts").write_text(
        "import { helper } from './lib';\nexport function caller() { return helper(); }\n"
    )
    assert index_workspace(root).indexed_files == 2
    for name, expected in (("helper", {"lib.ts"}), ("renamed", {"lib.ts", "caller.ts"})):
        lib.write_text(f"export function {name}() {{ return 2; }}\n")
        with patch.object(seed_checksum, "_sum", wraps=seed_checksum._sum) as checksum:
            WatchWorker(root).apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
            assert [call.args[1] for call in checksum.call_args_list] == [expected] * 2
        _verify(root)
    assert index_workspace(_linked(root)).skipped_files == 2


@pytest.mark.parametrize("already_declared", [True, False])
def test_changed_import_fingerprint_advances_seed_with_unchanged_caller_edges(
    main: Path, already_declared: bool
) -> None:
    lib = main / "lib.ts"
    source = "export function actual() {return 1}\nfunction unrelated() {}"
    lib.write_text(source if already_declared else source.splitlines()[0])
    (main / "caller.ts").write_text("import {actual} from './lib.js'; function caller(){actual()}")
    assert index_workspace(main, force=True).indexed_files == 5

    def evidence() -> tuple[str, list[tuple[object, ...]]]:
        with closing(sqlite3.connect(db_file_path(main))) as db:
            signature = db.execute(
                "SELECT value FROM python_import_facts "
                "WHERE file_id='caller.ts' AND kind='ts:module'"
            ).fetchone()
            assert signature is not None
            edges = db.execute(
                "SELECT * FROM relations WHERE file_id='caller.ts' ORDER BY id"
            ).fetchall()
            return signature[0], edges

    before, initial_edges = evidence()
    lib.write_text(source.replace("function unrelated", "export function unrelated"))
    WatchWorker(main).apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
    after, current_edges = evidence()
    assert before != after
    assert initial_edges == current_edges
    _verify(main)
    linked = _linked(main)
    assert index_workspace(linked).skipped_files == 5
    assert _rows(main) == _rows(linked)


@pytest.mark.parametrize("move", ["popular", "isolated", "none"])
def test_worktree_strategy_counts_affected_files_once(main: Path, move: str) -> None:
    for i in range(24):
        (main / f"consumer{i}.py").write_text(
            f"from lib import helper\n\ndef use{i}(): helper(); helper()\n"
        )
    assert index_workspace(main).indexed_files == 24
    _verify(main)
    target = _linked(main)
    if move == "popular":
        (target / "lib.py").rename(target / "moved.py")
    elif move == "isolated":
        (target / "still.py").rename(target / "moved.py")
    else:
        (target / "lib.py").write_text("def helper(): return 42\n")
    with patch.object(
        worktrees, "copy_verified_rows", wraps=seed_checksum.copy_verified_rows
    ) as copy:
        result = index_workspace(target)
    assert not result.failed_files
    if move == "popular":
        copy.assert_not_called()
        assert result.indexed_files == 27
    else:
        copy.assert_called_once()
        assert result.skipped_files == 26
    actual = _rows(target)
    assert index_workspace(target, force=True).indexed_files == 27
    assert _rows(target) == actual
    _verify(main)


def test_failed_cost_estimate_uses_clean_build(main: Path) -> None:
    _edit(main)
    target = _linked(main)
    with patch.object(worktrees, "_expensive_removals", side_effect=sqlite3.OperationalError):
        assert index_workspace(target).indexed_files == 3
    assert _rows(target) == _rows(main)


def test_nested_worktree_inventory_preserves_unchanged_files(main: Path) -> None:
    folder = main / "café" / "src"
    folder.mkdir(parents=True)
    (folder / "helper.py").write_text("def helper(): return 42\n")
    for number in range(12):
        (folder / f"use{number}.py").write_text(f"def use{number}(): helper()\n")
    assert index_workspace(main).indexed_files == 13
    linked = _linked(main)
    assert index_workspace(linked).skipped_files == 16
    renamed = _linked(main, "renamed")
    (renamed / "café").rename(renamed / "moved")
    with patch.object(worktrees, "copy_verified_rows", side_effect=AssertionError):
        assert index_workspace(renamed).indexed_files == 16
    actual = _rows(renamed)
    assert index_workspace(renamed, force=True).indexed_files == 16
    assert _rows(renamed) == actual


def test_pending_sweep_is_local_to_the_donor(main: Path) -> None:
    _edit(main)
    (main / "still.py").write_text("def still(): return 10\n")
    batch, _, _ = build_reconcile_batch(main, publish=True)
    assert batch.refresh_id
    _verify(main)
    linked = _linked(main)
    assert index_workspace(linked).skipped_files == 2
    assert SymbolIndex(db_file_path(linked), read_only=True).get_meta(PENDING_REFRESH_KEY) is None
    assert (
        SymbolIndex(db_file_path(main), read_only=True).get_meta(PENDING_REFRESH_KEY)
        == batch.refresh_id
    )
    reconcile_workspace(main)
    _verify(main)
