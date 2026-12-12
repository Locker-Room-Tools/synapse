"""Workspace index retention and conservative cleanup."""

import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest

from synapse.cli.main import main
from synapse.core.cache import list_indexes, prune_index
from synapse.core.indexing import index_workspace
from synapse.core.watch.supervisor import WatchLock
from synapse.core.workspace import (
    data_dir_path,
    db_file_path,
    metadata_file_path,
    record_workspace_use,
    watch_state_file_path,
)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    root = tmp_path / "project"
    root.mkdir()
    (root / "main.py").write_text("def hello(): pass\n")
    index_workspace(root)
    return root


def _age(root: Path, days: int) -> None:
    when = time.time() - days * 86400
    os.utime(data_dir_path(root) / "last-used", (when, when))


def test_cache_inspection_is_read_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = tmp_path / "data"
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(store))
    assert main(["cache", "list"]) == 0
    assert not store.exists()
    assert main(["cache", "prune", "--missing-days", "-1", "--apply"]) == 2


def test_prune_dry_run_and_rebuild(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _age(project, 31)
    database = db_file_path(project)
    size = database.stat().st_size
    metadata = metadata_file_path(project).read_bytes()
    extra = database.parent / "notes"
    extra.write_text("keep")
    assert main(["cache", "prune", "--json"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["eligible_bytes"] == size > 0
    assert preview["removed_bytes"] == 0
    assert database.is_file()
    assert main(["cache", "prune", "--json", "--apply"]) == 0
    assert json.loads(capsys.readouterr().out)["removed_bytes"] == size
    assert not database.exists()
    assert not list(database.parent.glob("index.sqlite-*"))
    assert extra.read_text() == "keep"
    assert metadata_file_path(project).read_bytes() == metadata
    assert (project / "main.py").is_file()
    assert list_indexes() == []
    assert index_workspace(project).total_symbols == 1
    assert not list_indexes()[0].eligible


def test_missing_checkout_can_return_during_grace_period(project: Path) -> None:
    _age(project, 8)
    assert not list_indexes()[0].eligible
    moved = project.rename(project.with_name("away"))
    assert not list_indexes(missing_days=9)[0].eligible
    entry = list_indexes()[0]
    assert entry.state == "missing" and entry.eligible
    moved.rename(project)
    assert not prune_index(entry)
    project.rename(moved)
    assert prune_index(list_indexes()[0])
    assert not project.exists()
    assert (moved / "main.py").is_file()


def test_recent_use_overrides_old_snapshot(project: Path) -> None:
    _age(project, 35)
    old = list_indexes()[0]
    record_workspace_use(project)
    marker = data_dir_path(project) / "last-used"
    stamp = marker.stat().st_mtime_ns
    record_workspace_use(project)
    assert marker.stat().st_mtime_ns == stamp
    assert not prune_index(old)
    assert db_file_path(project).exists()


def test_locked_index_and_live_watch_are_protected(project: Path) -> None:
    _age(project, 60)
    old = list_indexes()[0]
    with WatchLock(project):
        assert not prune_index(old)
    watch_state_file_path(project).write_text(json.dumps({"running": True, "pid": os.getpid()}))
    assert list_indexes()[0].state == "active"
    assert not prune_index(old)
    assert db_file_path(project).is_file()


def test_sqlite_reader_blocks_pruning(project: Path) -> None:
    _age(project, 60)
    with closing(sqlite3.connect(db_file_path(project))) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM symbols").fetchall()
        entry = list_indexes()[0]
        assert entry.eligible and not prune_index(entry)
        assert reader.execute("SELECT count(*) FROM symbols").fetchone()[0] == 1
    assert db_file_path(project).exists()


def test_unrecognized_database_is_preserved(project: Path) -> None:
    _age(project, 60)
    database = db_file_path(project)
    database.unlink()
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("CREATE TABLE unrelated (id INTEGER)")
    assert not prune_index(list_indexes()[0])
    assert database.exists()


@pytest.mark.parametrize("filename", ["metadata.json", "watch.json"])
def test_corrupt_state_fails_closed(project: Path, filename: str) -> None:
    _age(project, 60)
    (data_dir_path(project) / filename).write_text("{")
    assert not list_indexes()[0].eligible
    assert db_file_path(project).is_file()


def test_legacy_and_mismatched_metadata(project: Path) -> None:
    (data_dir_path(project) / "last-used").unlink()
    assert list_indexes()[0].age_days == 0
    metadata = metadata_file_path(project)
    info = json.loads(metadata.read_text())
    info["path"] = str(project.parent)
    metadata.write_text(json.dumps(info))
    assert list_indexes()[0].state == "unverified"


def test_reject_linked_database(project: Path) -> None:
    _age(project, 60)
    database = db_file_path(project)
    target = database.rename(project.parent / "unrelated")
    try:
        database.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"Symlinks not available: {exc}")
    assert not list_indexes()[0].eligible
    assert target.exists()


def test_missing_only_excludes_existing_workspaces(project: Path) -> None:
    _age(project, 40)
    args = ["cache", "prune", "--missing-only", "--apply"]
    assert main(args) == 0
    assert db_file_path(project).is_file()
    project.rename(project.with_name("moved"))
    assert main(args) == 0
    assert not db_file_path(project).exists()
