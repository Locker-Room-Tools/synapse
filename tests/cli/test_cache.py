"""Workspace index retention and conservative cleanup."""

import json
import os
import sqlite3
import sys
import time
from argparse import Namespace
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import pytest

from synapse.cli import cache
from synapse.cli.main import main
from synapse.core.cache import (
    CacheEntry,
    CachePolicy,
    cache_policy,
    collect_cache,
    list_indexes,
    plan_eviction,
    prune_index,
)
from synapse.core.indexing import index_workspace
from synapse.core.watch.supervisor import WatchAlreadyRunning, WatchLock
from synapse.core.workspace import (
    data_dir_path,
    data_root,
    db_file_path,
    metadata_file_path,
    record_workspace_use,
    watch_state_file_path,
)

CACHE_STAMP = (
    "shared-cache-last-run.json" if sys.platform in {"darwin", "linux"} else "cache-last-run.json"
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


def test_recent_use_without_no_follow_utime(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _age(project, 35)
    old = list_indexes()[0]
    real_utime = os.utime

    def plain_utime(path: Path) -> None:
        real_utime(path)

    monkeypatch.setattr(os, "utime", plain_utime)
    record_workspace_use(project)
    assert not list_indexes()[0].eligible
    assert not prune_index(old)


def test_use_marker_cannot_touch_a_linked_file(project: Path) -> None:
    _age(project, 35)
    marker = data_dir_path(project) / "last-used"
    alias = project / "alias"
    alias.hardlink_to(marker)
    before = alias.stat().st_mtime_ns
    record_workspace_use(project)
    assert alias.stat().st_mtime_ns == before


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


def test_quota_plan_orders_by_exact_usage_and_preserves_grace() -> None:
    entries = [
        CacheEntry("recent", "/", 20, 2, "present", False, 200),
        CacheEntry("old", "/", 10, 2, "present", False, 100),
        CacheEntry("expired", "/", 10, 50, "present", True, 1),
        CacheEntry("fresh", "/", 10, 0, "present"),
        CacheEntry("drive", "/", 10, 6, "missing"),
        CacheEntry("unknown", None, 10, None, "unverified"),
        CacheEntry("busy", "/", 10, 90, "active"),
        CacheEntry("current", "/", 10, 90, "present", True),
    ]

    def selected(limit: int) -> list[str]:
        plan = plan_eviction(entries, max_bytes=limit, protected="current")
        return [e.workspace_id for e in plan if e.eligible]

    assert selected(80) == ["expired"]
    assert selected(70) == ["old", "expired"]
    assert selected(1) == ["recent", "old", "expired"]


def test_quota_rechecks_usage_even_within_same_day(project: Path) -> None:
    _age(project, 2)
    entry = plan_eviction(list_indexes(), max_bytes=1)[0]
    assert entry.eligible
    _age(project, 2)
    marker = data_dir_path(project) / "last-used"
    when = entry.last_used_ns + 10**9
    os.utime(marker, ns=(when, when))
    assert not prune_index(entry, unused_days=1)
    assert db_file_path(project).is_file()
    assert prune_index(plan_eviction(list_indexes(), max_bytes=1)[0], unused_days=1)


def test_daily_collection_respects_a_recent_stamp_ahead_of_wall_time(project: Path) -> None:
    CachePolicy(enabled=True).save()
    _age(project, 45)
    stamp = data_root() / CACHE_STAMP
    stamp.write_text("{}")
    future = time.time() + 5
    os.utime(stamp, (future, future))
    collect_cache(project.parent)
    assert db_file_path(project).exists()
    assert stamp.read_text() == "{}"


def test_daily_collection_is_opt_in_and_global(project: Path) -> None:
    current = project.parent / "other"
    current.mkdir()
    (current / "other.py").write_text("x = 1")
    index_workspace(current)
    for root in (project, current):
        _age(root, 45)
    stamp = data_root() / CACHE_STAMP
    collect_cache(current)
    assert not stamp.exists() and db_file_path(project).exists()
    assert main(["cache", "auto", "--enable", "--max-gb", "8"]) == 0
    assert cache_policy() == CachePolicy(enabled=True, max_gb=8)
    with WatchLock.for_maintenance("cache-gc"), pytest.raises(WatchAlreadyRunning):
        collect_cache(current)
    assert not stamp.exists()
    collect_cache(current)
    assert not db_file_path(project).exists()
    assert json.loads(stamp.read_text())["removed_indexes"] == 1
    assert str(project) not in stamp.read_text()
    collect_cache(project)
    assert db_file_path(current).exists()
    yesterday = time.time() - 86401
    os.utime(stamp, (yesterday, yesterday))
    assert main(["cache", "auto", "--disable"]) == 0
    collect_cache(project)
    assert db_file_path(current).exists()
    assert main(["cache", "auto", "--enable"]) == 0
    assert cache_policy() == CachePolicy(enabled=True, max_gb=8)
    collect_cache(project)
    assert not db_file_path(current).exists()


def test_invalid_policy_never_authorizes_cleanup(project: Path) -> None:
    _age(project, 31)
    for contents in (
        "{",
        '{"enabled":true}',
        '{"enabled":1,"unused_days":1,"missing_days":1,"max_gb":1}',
    ):
        (data_root() / "cache-policy.json").write_text(contents)
        assert cache_policy() is None
        collect_cache(project.parent)
        assert db_file_path(project).is_file()
    assert main(["cache", "auto", "--enable", "--max-gb", "0"]) == 2
    assert main(["cache", "auto", "--missing-days", "1"]) == 2
    assert main(["cache", "prune", "--max-gb", "-1", "--apply"]) == 2
    assert db_file_path(project).exists()


def test_cleanup_setup_consent_is_optional_and_remembered(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer = Mock(return_value="")
    monkeypatch.setattr("builtins.input", answer)
    monkeypatch.setattr(cache, "_interactive", lambda: False)
    cache.maybe_offer_cleanup(Namespace())
    monkeypatch.setattr(cache, "_interactive", lambda: True)
    for flag in ("offline", "json", "dry_run"):
        cache.maybe_offer_cleanup(Namespace(**{flag: True}))
    answer.assert_not_called()
    cache.maybe_offer_cleanup(Namespace())
    cache.maybe_offer_cleanup(Namespace())
    answer.assert_called_once()
    assert cache_policy() == CachePolicy(enabled=False)


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="Unix watch host")
def test_shared_collection_uses_independent_store_and_stamp(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_SHARED_WATCH", "0")
    index_workspace(project)
    CachePolicy(enabled=True).save()
    legacy_db = db_file_path(project)
    _age(project, 45)
    collect_cache(project)
    monkeypatch.delenv("SYNAPSE_SHARED_WATCH")
    index_workspace(project)
    _age(project, 45)
    collect_cache(project.parent)
    assert legacy_db.is_file()
    assert not db_file_path(project).exists()
