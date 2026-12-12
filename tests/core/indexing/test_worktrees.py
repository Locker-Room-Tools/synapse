"""Private worktree snapshot selection, validation and publication."""

import json
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event

import pytest

from synapse.core.indexing import index_workspace, pipeline, worktrees
from synapse.core.lifecycle import ensure_navigation_ready
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import WatchAlreadyRunning, request_watch_stop
from synapse.core.workspace import data_dir_path, db_file_path, read_metadata, watch_lock_path


def _link(main: Path, target: Path) -> None:
    admin = main / ".git" / "worktrees" / target.name
    admin.mkdir(parents=True)
    (admin / "commondir").write_text("../..\n")
    (admin / "gitdir").write_text(f"{target / '.git'}\n")
    (target / ".git").write_text(f"gitdir: {admin}\n")


@pytest.fixture
def checkouts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    monkeypatch.delenv("SYNAPSE_WORKTREE_REUSE", raising=False)
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    main, linked = tmp_path / "main", tmp_path / "topic branch"
    main.mkdir()
    (main / "lib.py").write_text("def helper(): return 1\n")
    (main / "caller.py").write_text("from lib import helper\n\ndef caller(): helper()\n")
    (main / "private.py").write_text("def donoronlysecret(): return 'private payload'\n")
    shutil.copytree(main, linked)
    _link(main, linked)
    assert index_workspace(main).indexed_files == 3
    return main, linked


def _rows(root: Path) -> list[list[tuple[object, ...]]]:
    with closing(sqlite3.connect(db_file_path(root))) as conn:
        assert conn.execute("SELECT DISTINCT project_root FROM files").fetchall() == [(str(root),)]
        assert conn.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        conn.execute("INSERT INTO symbols_fts(symbols_fts,rank) VALUES('integrity-check',1)")
        return [
            conn.execute(f"SELECT * FROM {table} ORDER BY 1,2,3").fetchall()
            for table in ("symbols", "relations", "python_import_facts")
        ] + [conn.execute("SELECT * FROM index_meta ORDER BY key").fetchall()]


def test_reconcile_and_scrub_before_publication(checkouts: tuple[Path, Path]) -> None:
    main, linked = checkouts
    original = _rows(main)
    (linked / ".synapseignore").write_text("private.py\n")
    (linked / "lib.py").write_text("def helper(): return 2\n")
    (linked / "added.py").write_text("def added(): pass\n")
    stats = index_workspace(linked)
    assert (stats.skipped_files, stats.indexed_files, stats.removed_files) == (1, 2, 1)
    assert _rows(main) == original
    snapshot = _rows(linked)
    data = db_file_path(linked).read_bytes()
    assert b"private payload" not in data and b"donoronlysecret" not in data
    assert index_workspace(linked, force=True).indexed_files == 3
    assert snapshot == _rows(linked)


def test_navigation_reuses_unchanged_files_after_eviction(
    checkouts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    main, linked = checkouts
    assert index_workspace(linked).skipped_files == 3
    db_file_path(linked).unlink()
    monkeypatch.setattr(pipeline, "parse_source", lambda *a, **k: pytest.fail("parsed"))
    try:
        assert ensure_navigation_ready(linked) == linked
        assert _rows(linked) == _rows(main)
        assert read_metadata(linked) != read_metadata(main)
    finally:
        request_watch_stop(linked)
        assert wait_for_watch_to_stop(linked)


@pytest.mark.parametrize(
    "reason",
    [
        "disabled",
        "forced",
        "missing",
        "corrupt",
        "grammar",
        "writer",
        "backlink",
        "common",
        "wrong-root",
        "unreadable",
        "wal",
        "relations",
        "link",
    ],
)
def test_untrusted_or_unavailable_donor_builds_from_scratch(
    checkouts: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
) -> None:
    main, linked = checkouts
    expected = _rows(main)
    db = db_file_path(main)
    stamp = db.parent / "worktree-seed.json"
    admin = main / ".git" / "worktrees" / linked.name
    if reason == "disabled":
        monkeypatch.setenv("SYNAPSE_WORKTREE_REUSE", "0")
    elif reason == "missing":
        stamp.unlink()
    elif reason == "corrupt":
        stamp.write_text("{")
    elif reason == "grammar":
        monkeypatch.setattr(worktrees, "grammar_fingerprint", lambda names: "changed")
    elif reason == "writer":
        monkeypatch.setattr(worktrees, "reference_extraction_fingerprint", lambda: "changed")
    elif reason == "backlink":
        (admin / "gitdir").write_text(str(main / ".git"))
    elif reason == "common":
        (admin / "commondir").write_text(str(main))
    elif reason == "wrong-root":
        path = db.parent / "metadata.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "path": str(linked)}))
    elif reason == "unreadable":
        db.write_bytes(b"not SQLite")
    elif reason == "link":
        original = db.rename(db.with_suffix(".original"))
        try:
            db.symlink_to(original)
        except OSError as exc:
            pytest.skip(f"Symlinks not available: {exc}")
    if reason in ("wal", "relations"):
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA wal_autocheckpoint=0")
            conn.execute("DELETE FROM relations")
            conn.commit()
            if reason == "wal":
                assert db.with_name("index.sqlite-wal").stat().st_size
                assert index_workspace(linked).indexed_files == 3
                assert _rows(linked) == expected
                return
    assert index_workspace(linked, force=reason == "forced").indexed_files == 3
    assert _rows(linked) == expected


def test_partial_backup_is_never_used(
    checkouts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    main, linked = checkouts

    def fail(source: Path, staging: Path, root: Path) -> None:
        staging.write_bytes(b"interrupted")
        raise sqlite3.OperationalError("busy")

    monkeypatch.setattr(worktrees, "_backup", fail)
    assert index_workspace(linked).indexed_files == 3
    assert _rows(linked) == _rows(main)
    assert not list(data_dir_path(linked).glob("*.tmp*"))


def test_interruption_leaves_no_visible_target(
    checkouts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    main, linked = checkouts

    def fail(staging: Path, destination: Path) -> None:
        assert staging.is_file() and not destination.exists()
        raise OSError("publish failed")

    with monkeypatch.context() as patch:
        patch.setattr(pipeline, "atomic_replace_database", fail)
        with pytest.raises(OSError, match="publish failed"):
            index_workspace(linked)
    assert not db_file_path(linked).exists() and read_metadata(linked) is None
    assert not list(data_dir_path(linked).glob("*.tmp*"))
    assert not watch_lock_path(linked).exists()
    assert index_workspace(linked).skipped_files == 3
    assert _rows(linked) == _rows(main)


def test_target_lock_is_held_without_owning_the_donor(
    checkouts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    main, linked = checkouts
    ready, release = Event(), Event()
    backup = worktrees._backup

    def pause(source: Path, staging: Path, root: Path) -> None:
        backup(source, staging, root)
        ready.set()
        assert release.wait(5)

    monkeypatch.setattr(worktrees, "_backup", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(index_workspace, linked)
        try:
            assert ready.wait(5)
            assert not db_file_path(linked).exists()
            assert not watch_lock_path(main).exists()
            with pytest.raises(WatchAlreadyRunning):
                index_workspace(linked)
            (linked / "added.py").write_text("def added(): pass\n")
        finally:
            release.set()
        stats = future.result()
        assert (stats.skipped_files, stats.indexed_files) == (3, 1)
    assert not watch_lock_path(linked).exists()


def test_divergence_skips_the_copy(
    checkouts: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main, linked = checkouts
    for path in linked.glob("*.py"):
        path.write_text("def replacement(): pass\n")
    with closing(sqlite3.connect(db_file_path(main))) as conn:
        assert not worktrees._worth_copying(conn, linked)
    monkeypatch.setattr(worktrees, "_digest", lambda path: pytest.fail("copied"))
    assert index_workspace(linked).indexed_files == 3
