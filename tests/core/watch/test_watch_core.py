"""Tests for watch daemon core components."""

import errno
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from synapse.core.config import IgnoreMatcher, write_project_ignored_directories
from synapse.core.index import SymbolIndex, compute_repo_map, load_repo_map
from synapse.core.indexing import iter_source_entries
from synapse.core.indexing.crawler import hash_source as calculate_source_hash
from synapse.core.indexing.crawler import iter_source_files
from synapse.core.indexing.parser import ParsedSource
from synapse.core.indexing.parser import parse_source as parse_source_bytes
from synapse.core.watch.debounce import CoalescingBuffer
from synapse.core.watch.events import ChangeEvent, ChangeKind, EventNormalizer
from synapse.core.watch.reconcile import PollingSweep, reconcile_workspace
from synapse.core.watch.state import (
    WatchStatus,
    append_journal_complete,
    append_journal_intent,
    pid_is_running,
    read_unfinished_journal,
    read_watch_status,
    utc_now,
    watch_status_payload,
    write_watch_status,
)
from synapse.core.watch.supervisor import (
    WatchAlreadyRunning,
    WatchLock,
    request_watch_stop,
    run_watch_foreground,
)
from synapse.core.watch.worker import WatchWorker
from synapse.core.workspace import db_path, watch_journal_path, watch_lock_path, workspace_id


def _status(workspace_root: Path, *, running: bool, pid: int | None = None) -> WatchStatus:
    return WatchStatus(
        workspace_path=str(workspace_root),
        workspace_id=workspace_id(workspace_root),
        running=running,
        backend="polling",
        degraded=False,
        pending=3 if running else 0,
        pid=pid,
        started_at=utc_now() if running else None,
        stopped_at=None,
        last_event_ts=None,
        last_full_sweep_ts="2026-01-01T00:00:00+00:00",
        last_reconcile_started_at=None,
        last_reconcile_finished_at=None,
        errors_count=0,
        errors=[],
    )


def test_event_normalizer_filters_ignored_temp_and_unsupported_paths(tmp_path: Path) -> None:
    """Only supported source files inside non-ignored directories pass normalization."""
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    normalizer = EventNormalizer(workspace_root, IgnoreMatcher.from_entries({"node_modules"}))

    assert normalizer.normalize_path(workspace_root / "sample.py") == "sample.py"
    assert normalizer.normalize_path(workspace_root / "sample.py.tmp") is None
    assert normalizer.normalize_path(workspace_root / "README.txt") is None
    assert normalizer.normalize_path(workspace_root / "node_modules" / "lib.py") is None


def test_event_normalizer_handles_rename_delete_and_outside_paths(tmp_path: Path) -> None:
    """Rename/delete normalization stays workspace-relative and filters unsafe paths."""
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    normalizer = EventNormalizer(workspace_root, IgnoreMatcher.from_entries([]))

    delete = normalizer.normalize(ChangeKind.DELETE, workspace_root / "sample.py", timestamp=1.0)
    renamed_to_unsupported = normalizer.normalize(
        ChangeKind.RENAME,
        workspace_root / "README.md",
        old_path=workspace_root / "old.py",
        timestamp=2.0,
    )

    assert delete == ChangeEvent(ChangeKind.DELETE, "sample.py", 1.0)
    assert renamed_to_unsupported == ChangeEvent(ChangeKind.RENAME, None, 2.0, "old.py")
    assert normalizer.normalize_path(tmp_path / "outside.py") is None


def test_event_normalizer_preserves_a_file_symlink_workspace_path(tmp_path: Path) -> None:
    """Watch events identify a symlink lexically instead of leaking its target."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = tmp_path / "outside.py"
    target.write_text("def linked(): pass\n", encoding="utf-8")
    link = workspace / "linked.py"
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")

    assert (
        EventNormalizer(workspace, IgnoreMatcher.from_entries([])).normalize_path(link)
        == "linked.py"
    )


def test_event_normalizer_applies_directory_rules_to_directories_only(tmp_path: Path) -> None:
    """A file sharing a name with an ignored directory is not filtered as one."""
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    normalizer = EventNormalizer(workspace_root, IgnoreMatcher.from_entries({"build"}))

    assert normalizer.normalize_path(workspace_root / "build", require_language=False) == "build"
    assert normalizer.normalize_path(workspace_root / "build" / "out.py") is None


def test_event_normalizer_and_crawler_filter_identically(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Watch and crawl share one matcher, so anchored rules resolve the same way in both."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    workspace_root = tmp_path / "workspace"
    source_files = [
        workspace_root / "src" / "app.py",
        workspace_root / "src" / "generated" / "x.py",
        workspace_root / "pkg" / "src" / "generated" / "y.py",
    ]
    for source_file in source_files:
        source_file.parent.mkdir(parents=True, exist_ok=True)
        source_file.write_text("print('ok')\n", encoding="utf-8")
    write_project_ignored_directories(workspace_root, {"src/generated"})

    crawled = {
        path.relative_to(workspace_root).as_posix() for path in iter_source_files(workspace_root)
    }
    normalizer = EventNormalizer(workspace_root)
    normalized = {
        path.relative_to(workspace_root).as_posix()
        for path in source_files
        if normalizer.normalize_path(path) is not None
    }

    assert crawled == {"src/app.py", "pkg/src/generated/y.py"}
    assert normalized == crawled


def test_event_normalizer_applies_file_patterns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Watch filters file patterns too, not just the directories on the way to a file."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    workspace_root = tmp_path / "workspace"
    (workspace_root / "src").mkdir(parents=True)
    (workspace_root / ".synapseignore").write_text("*.min.js\n", encoding="utf-8")
    normalizer = EventNormalizer(workspace_root)

    assert normalizer.normalize_path(workspace_root / "src" / "app.min.js") is None
    assert normalizer.normalize_path(workspace_root / "src" / "app.js") == "src/app.js"


def test_coalescing_buffer_batches_latest_intent() -> None:
    """Debounce coalescing keeps the last path intent and emits bounded batches."""
    buffer = CoalescingBuffer(debounce_ms=100, max_latency_ms=1_000, batch_size=10)

    buffer.add(ChangeEvent(ChangeKind.CREATE, "sample.py", 0.0))
    buffer.add(ChangeEvent(ChangeKind.MODIFY, "sample.py", 0.05))
    buffer.add(ChangeEvent(ChangeKind.RENAME, "new.py", 0.1, old_rel_path="old.py"))
    batch = buffer.flush_ready(now=0.25)

    assert batch.reindex_paths == ["new.py", "sample.py"]
    assert batch.remove_paths == ["old.py"]
    assert buffer.pending_count() == 0


def test_coalescing_buffer_covers_cancellation_latency_batching_and_overflow() -> None:
    """Future event mode behavior is pinned even while supervisor uses polling."""
    buffer = CoalescingBuffer(debounce_ms=100, max_latency_ms=500, batch_size=1)

    buffer.add(ChangeEvent(ChangeKind.CREATE, "created.py", 0.0))
    buffer.add(ChangeEvent(ChangeKind.DELETE, "created.py", 0.05))
    buffer.add(ChangeEvent(ChangeKind.MODIFY, "stale.py", 0.0))
    buffer.add(ChangeEvent(ChangeKind.OVERFLOW, None, 0.0))

    first = buffer.flush_ready(now=0.55)
    second = buffer.flush_ready(now=0.55, force=True)

    assert first.remove_paths == ["created.py"]
    assert first.reindex_paths == []
    assert second.reindex_paths == ["stale.py"]
    assert buffer.pending_count() == 0


def test_watch_worker_indexes_skips_updates_and_removes_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The watch worker applies idempotent file-grained index updates."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    source_path = workspace_root / "sample.py"
    source_path.write_text("def alpha():\n    return 1\n", encoding="utf-8")
    worker = WatchWorker(workspace_root)

    first = worker.apply_batch(reindex_paths=["sample.py"], remove_paths=[])
    second = worker.apply_batch(reindex_paths=["sample.py"], remove_paths=[])
    source_path.write_text("def beta():\n    return 2\n", encoding="utf-8")
    third = worker.apply_batch(reindex_paths=["sample.py"], remove_paths=[])
    source_path.unlink()
    fourth = worker.apply_batch(reindex_paths=[], remove_paths=["sample.py"])

    index = SymbolIndex(db_path(workspace_root))
    assert (first.indexed_files, second.skipped_files, third.indexed_files) == (1, 1, 1)
    assert fourth.removed_files == 1
    assert index.list_indexed_files() == []


def test_watch_worker_rejects_missing_workspace_before_cache_creation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Watch initialization validates its workspace before allocating state."""
    data_root = tmp_path / "data-root"
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(data_root))

    with pytest.raises(NotADirectoryError, match="Workspace is not a directory"):
        WatchWorker(tmp_path / "missing")

    assert not data_root.exists()


def test_watch_worker_reindex_of_missing_path_removes_existing_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When a path appears in both intents, missing-file reindex still converges deletes."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    source_path = workspace_root / "sample.py"
    source_path.write_text("def alpha(): pass\n", encoding="utf-8")
    worker = WatchWorker(workspace_root)
    worker.apply_batch(reindex_paths=["sample.py"], remove_paths=[])
    source_path.unlink()

    result = worker.apply_batch(reindex_paths=["sample.py"], remove_paths=["sample.py"])

    assert result.removed_files == 1
    assert SymbolIndex(db_path(workspace_root)).list_indexed_files() == []


def test_watch_reference_reconciliation_handles_add_rename_and_delete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Watch batches update references in callers omitted from the event batch."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    caller = workspace / "caller.py"
    target = workspace / "target.py"
    caller.write_text("def caller():\n    return helper()\n", encoding="utf-8")
    worker = WatchWorker(workspace)

    worker.apply_batch(reindex_paths=["caller.py"], remove_paths=[])
    assert len(worker.index.get_references_by_name("helper")) == 1

    target.write_text("def helper():\n    return 1\n", encoding="utf-8")
    worker.apply_batch(reindex_paths=["target.py"], remove_paths=[])
    helper = worker.index.get_definition("helper")[0]
    assert len(worker.index.get_references(helper.id)) == 1

    duplicate = workspace / "other.py"
    duplicate.write_text("def helper(): pass\n", encoding="utf-8")
    worker.apply_batch(reindex_paths=["other.py"], remove_paths=[])
    assert worker.index.get_references(helper.id) == []

    duplicate.unlink()
    worker.apply_batch(reindex_paths=[], remove_paths=["other.py"])
    assert len(worker.index.get_references(helper.id)) == 1

    target.write_text("def renamed():\n    return 1\n", encoding="utf-8")
    worker.apply_batch(reindex_paths=["target.py"], remove_paths=[])
    assert len(worker.index.get_references_by_name("helper")) == 1

    caller.write_text("def caller():\n    return renamed()\n", encoding="utf-8")
    worker.apply_batch(reindex_paths=["caller.py"], remove_paths=[])
    renamed = worker.index.get_definition("renamed")[0]
    assert len(worker.index.get_references(renamed.id)) == 1

    target.unlink()
    worker.apply_batch(reindex_paths=[], remove_paths=["target.py"])
    assert len(worker.index.get_references_by_name("renamed")) == 1


def test_watch_skips_dependents_until_a_binding_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "target.py"
    target.write_text("def helper():\n    return 1\n", encoding="utf-8")
    (workspace / "caller.py").write_text("helper()\n", encoding="utf-8")
    worker = WatchWorker(workspace)
    worker.apply_batch(reindex_paths=["caller.py", "target.py"], remove_paths=[])
    original = worker.index.get_definition("helper")[0]
    assert len(worker.index.get_references(original.id)) == 1

    parsed_dependents: list[str] = []

    def track_parse(
        path: Path, language: str, source_bytes: bytes, *, workspace_root: Path
    ) -> ParsedSource:
        parsed_dependents.append(path.name)
        return parse_source_bytes(path, language, source_bytes, workspace_root=workspace_root)

    monkeypatch.setattr("synapse.core.indexing.references.parse_source", track_parse)
    target.write_text("def helper():\n    return len(())\n", encoding="utf-8")
    reconcile_workspace(workspace)

    assert parsed_dependents == []
    assert len(worker.index.get_references(original.id)) == 1
    assert len(worker.index.get_references_by_name("len")) == 1

    target.write_text("\ndef helper():\n    return len(())\n", encoding="utf-8")
    reconcile_workspace(workspace)

    assert parsed_dependents == ["caller.py"]
    moved = worker.index.get_definition("helper")[0]
    assert moved.id != original.id
    assert worker.index.get_references(original.id) == []
    assert len(worker.index.get_references(moved.id)) == 1


def test_watch_reference_reconciliation_has_no_256_file_cutoff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every dependent caller is reconciled when a target name changes."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "target.py"
    target.write_text("def helper():\n    return 1\n", encoding="utf-8")
    caller_paths: list[str] = []
    for index in range(257):
        relative_path = f"caller_{index:03}.py"
        caller_paths.append(relative_path)
        (workspace / relative_path).write_text(
            f"def caller_{index}():\n    return helper()\n",
            encoding="utf-8",
        )
    worker = WatchWorker(workspace)
    worker.apply_batch(
        reindex_paths=[*caller_paths, "target.py"],
        remove_paths=[],
    )
    helper = worker.index.get_definition("helper")[0]
    assert len(worker.index.get_references(helper.id)) == 257

    target.write_text("def renamed():\n    return 1\n", encoding="utf-8")
    worker.apply_batch(reindex_paths=["target.py"], remove_paths=[])

    assert len(worker.index.get_references_by_name("helper")) == 257
    assert worker.index.get_references(helper.id) == []


def test_watch_reconcile_reads_hashes_and_parses_changed_file_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Polling reconciliation passes changed files through one worker read and parse."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = workspace / "sample.py"
    source.write_text("def alpha():\n    return 1\n", encoding="utf-8")
    reconcile_workspace(workspace)
    source.write_text("def beta():\n    return 2\n", encoding="utf-8")
    original_read_bytes = Path.read_bytes
    calls = {"read": 0, "hash": 0, "parse": 0}

    def counting_read_bytes(path: Path) -> bytes:
        if path == source:
            calls["read"] += 1
        return original_read_bytes(path)

    def counting_hash_source(source_bytes: bytes) -> str:
        calls["hash"] += 1
        return calculate_source_hash(source_bytes)

    def counting_parse_source(
        path: Path,
        language: str,
        source_bytes: bytes,
        workspace_root: Path | None = None,
    ) -> ParsedSource:
        calls["parse"] += 1
        return parse_source_bytes(path, language, source_bytes, workspace_root)

    monkeypatch.setattr(Path, "read_bytes", counting_read_bytes)
    monkeypatch.setattr("synapse.core.watch.reconcile.hash_source", counting_hash_source)
    monkeypatch.setattr("synapse.core.indexing.pipeline.parse_source", counting_parse_source)

    reconcile_workspace(workspace)

    assert calls == {"read": 1, "hash": 1, "parse": 1}


def test_watch_worker_parse_failure_leaves_unfinished_journal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Failed transactions keep the intent journal for startup reconcile recovery."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    (workspace_root / "sample.py").write_text("def alpha(): pass\n", encoding="utf-8")

    def fail_parse(*_args: object, **_kwargs: object) -> list[object]:
        raise RuntimeError("parse boom")

    monkeypatch.setattr("synapse.core.indexing.pipeline.parse_source", fail_parse)

    with pytest.raises(RuntimeError, match="parse boom"):
        WatchWorker(workspace_root).apply_batch(reindex_paths=["sample.py"], remove_paths=[])

    unfinished = read_unfinished_journal(workspace_root)
    assert len(unfinished) == 1
    assert unfinished[0].reindex_paths == ["sample.py"]


def test_reconcile_workspace_converges_index_to_filesystem(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reconciliation catches creates and deletes without relying on events."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    source_path = workspace_root / "sample.py"
    source_path.write_text("def alpha():\n    return 1\n", encoding="utf-8")

    first = reconcile_workspace(workspace_root)
    source_path.unlink()
    second = reconcile_workspace(workspace_root)

    assert first.indexed_files == 1
    assert second.removed_files == 1
    assert SymbolIndex(db_path(workspace_root)).list_indexed_files() == []


def test_reconcile_workspace_handles_rename_as_delete_plus_create(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Polling reconcile treats renames as old-path removal and new-path indexing."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    old_path = workspace_root / "old.py"
    old_path.write_text("def alpha(): pass\n", encoding="utf-8")
    reconcile_workspace(workspace_root)

    old_path.rename(workspace_root / "new.py")
    result = reconcile_workspace(workspace_root)

    indexed_paths = [
        item.path for item in SymbolIndex(db_path(workspace_root)).list_indexed_files()
    ]
    assert result.indexed_files == 1
    assert result.removed_files == 1
    assert indexed_paths == ["new.py"]


def test_reconcile_workspace_removes_files_after_ignore_config_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Changing ignored directories converges previously indexed files out of the DB."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    workspace_root = tmp_path / "workspace"
    generated = workspace_root / "generated"
    generated.mkdir(parents=True)
    (generated / "sample.py").write_text("def alpha(): pass\n", encoding="utf-8")
    reconcile_workspace(workspace_root)
    config_path = tmp_path / "xdg" / "synapse" / "config.json"
    config_path.parent.mkdir(parents=True)
    config_path.write_text('{"ignored_directories": ["generated"]}\n', encoding="utf-8")

    result = reconcile_workspace(workspace_root)

    assert result.removed_files == 1
    assert SymbolIndex(db_path(workspace_root)).list_indexed_files() == []


def test_watch_journal_reports_unfinished_batches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Journal intents disappear from replay once a completion marker exists."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()

    append_journal_intent(
        workspace_root,
        batch_id="batch-1",
        reindex_paths=["sample.py"],
        remove_paths=[],
    )
    assert [item.batch_id for item in read_unfinished_journal(workspace_root)] == ["batch-1"]

    append_journal_complete(workspace_root, batch_id="batch-1")

    assert read_unfinished_journal(workspace_root) == []


def test_startup_journal_reconcile_truncates_unfinished_intents(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Foreground startup recovery reconciles and clears unfinished journal intents."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    (workspace_root / "sample.py").write_text("def alpha(): pass\n", encoding="utf-8")
    append_journal_intent(
        workspace_root,
        batch_id="unfinished",
        reindex_paths=["sample.py"],
        remove_paths=[],
    )

    run_watch_foreground(workspace_root, once=True)

    assert read_unfinished_journal(workspace_root) == []
    assert not watch_journal_path(workspace_root).exists()


@pytest.mark.slow
def test_watch_tracks_branch_switch_and_exits_when_git_removes_worktree(tmp_path: Path) -> None:
    repo = tmp_path / "main"
    repo.mkdir()
    checkout = tmp_path / "linked"

    def git(root: Path, *args: str) -> None:
        subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            check=True,
            capture_output=True,
        )

    git(repo, "init", "-b", "main")
    source = repo / "app.py"
    source.write_text("def original(): pass\n", encoding="utf-8")
    git(repo, "add", "app.py")
    git(repo, "commit", "-m", "original")
    git(repo, "worktree", "add", "-b", "feature", str(checkout))
    source.write_text("def replacement(): pass\n", encoding="utf-8")
    git(repo, "commit", "-am", "replacement")
    lock = watch_lock_path(checkout)
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "synapse",
            "watch",
            "start",
            "--foreground",
            "--workspace",
            str(checkout),
            "--poll-interval",
            "1",
        ],
        stderr=subprocess.PIPE,
        text=True,
    )

    def wait_for_symbol(name: str) -> None:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and process.poll() is None:
            if read_watch_status(checkout).last_full_sweep_ts and SymbolIndex(
                db_path(checkout)
            ).search_symbols(name):
                return
            time.sleep(0.05)
        pytest.fail(f"watch did not index {name}: {read_watch_status(checkout)}")

    try:
        wait_for_symbol("original")
        git(checkout, "checkout", "--detach", "main")
        wait_for_symbol("replacement")
        assert not SymbolIndex(db_path(checkout)).search_symbols("original")
        assert lock.exists()
        git(repo, "worktree", "remove", str(checkout))
        _, stderr = process.communicate(timeout=15)
        assert process.returncode == 0, stderr
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    status = read_watch_status(checkout)
    assert not status.running and status.stopped_at
    assert status.errors_count == 0
    assert not lock.exists()
    assert not checkout.exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows holds the lock file open")
def test_removal_during_reconcile_does_not_recreate_local_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(root / "cache"))

    def remove_workspace(_sweep: object, path: Path) -> None:
        path.rename(tmp_path / "removed")
        raise FileNotFoundError("source removed during reconcile")

    monkeypatch.setattr("synapse.core.watch.supervisor.PollingSweep.poll", remove_workspace)
    status = run_watch_foreground(root, once=True)
    assert not status.running and status.errors_count == 0
    assert not root.exists()


def test_watch_does_not_hide_directory_errors_in_existing_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(_sweep: object, _root: Path) -> None:
        raise NotADirectoryError("bad child path")

    monkeypatch.setattr("synapse.core.watch.supervisor.PollingSweep.poll", fail)
    with pytest.raises(NotADirectoryError, match="bad child path"):
        run_watch_foreground(tmp_path, once=True)
    assert read_watch_status(tmp_path).errors_count == 1
    assert not watch_lock_path(tmp_path).exists()


def test_run_watch_foreground_once_writes_stopped_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Foreground polling can run a bounded startup reconcile for supervisors/tests."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    (workspace_root / "sample.py").write_text("def alpha(): pass\n", encoding="utf-8")

    status = run_watch_foreground(workspace_root, once=True)

    persisted = read_watch_status(workspace_root)
    assert status.running is False
    assert persisted.running is False
    assert persisted.backend == "polling"
    assert SymbolIndex(db_path(workspace_root)).search_symbols("alpha")


@pytest.mark.skipif(sys.platform == "win32", reason="requires in-process SIGTERM delivery")
def test_sigterm_while_stop_event_lock_is_held_releases_watch_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    script = """
import signal
import sys
import threading
from pathlib import Path
from synapse.core.watch.supervisor import run_watch_foreground

class InterruptibleWaitEvent(threading.Event):
    def wait(self, timeout: float | None = None) -> bool:
        with self._cond:
            signal.raise_signal(signal.SIGTERM)
        return super().wait(timeout)

stop = InterruptibleWaitEvent()
status = run_watch_foreground(Path(sys.argv[1]), poll_interval_s=60, stop_event=stop)
assert stop.is_set()
assert not status.running
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(workspace_root)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert not watch_lock_path(workspace_root).exists()
    assert not read_watch_status(workspace_root).running


def test_watch_lock_replaces_stale_lock_and_blocks_live_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The singleton lock removes stale files but refuses live owners."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    lock_path = watch_lock_path(workspace_root)
    lock_path.write_text("12345\n", encoding="utf-8")
    monkeypatch.setattr("synapse.core.watch.supervisor.pid_is_running", lambda pid: False)

    lock = WatchLock(workspace_root)
    lock.acquire()
    lock.release()

    lock_path.write_text("12345\n", encoding="utf-8")
    monkeypatch.setattr("synapse.core.watch.supervisor.pid_is_running", lambda pid: True)
    with pytest.raises(WatchAlreadyRunning):
        WatchLock(workspace_root).acquire()


@pytest.mark.parametrize("handoff", [False, True])
def test_watch_lock_release_tolerates_a_reader_of_the_owner_pid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, handoff: bool
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    lock = WatchLock.for_handoff(tmp_path) if handoff else WatchLock(tmp_path)
    lock.acquire()
    unlink = Path.unlink
    first = True

    class SharingViolation(PermissionError):
        winerror = 32

    def overlap_reader(path: Path, missing_ok: bool = False) -> None:
        nonlocal first
        if path == lock.path and first:
            first = False
            with path.open("rb") as reader:
                assert int(reader.read()) == os.getpid()
                if sys.platform != "win32":
                    raise SharingViolation
                unlink(path, missing_ok=missing_ok)
        else:
            unlink(path, missing_ok=missing_ok)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", overlap_reader)
        lock.release()
    assert not first
    assert not lock.path.exists()
    with lock:
        assert lock.path.exists()


def test_concurrent_stale_watch_lock_reclamation_has_one_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    lock_path = watch_lock_path(workspace_root)
    lock_path.write_text("-1\n", encoding="utf-8")
    both_saw_stale = threading.Barrier(2)
    first_inside = threading.Event()
    second_attempted = threading.Event()
    thread_state = threading.local()
    read_owner = WatchLock._read_owner_pid
    reclaim = WatchLock._reclaim_stale_lock

    def synchronized_read(lock: WatchLock) -> int | None:
        owner = read_owner(lock)
        count = getattr(thread_state, "reads", 0) + 1
        thread_state.reads = count
        if count == 1:
            both_saw_stale.wait(timeout=5)
        elif threading.current_thread().name == "first" and count == 2:
            first_inside.set()
            assert second_attempted.wait(timeout=5)
        return owner

    def synchronized_reclaim(lock: WatchLock) -> None:
        if threading.current_thread().name == "second":
            assert first_inside.wait(timeout=5)
            second_attempted.set()
        reclaim(lock)

    monkeypatch.setattr(WatchLock, "_read_owner_pid", synchronized_read)
    monkeypatch.setattr(WatchLock, "_reclaim_stale_lock", synchronized_reclaim)

    def acquire(name: str) -> WatchLock | None:
        threading.current_thread().name = name
        lock = WatchLock(workspace_root)
        try:
            lock.acquire()
        except WatchAlreadyRunning:
            return None
        return lock

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(acquire, name) for name in ("first", "second")]
        locks = [future.result(timeout=10) for future in futures]
    owners = [lock for lock in locks if lock is not None]
    assert len(owners) == 1
    assert lock_path.read_text(encoding="utf-8").strip() == str(os.getpid())
    owners[0].release()


def test_stale_reclamation_mutex_is_released_when_process_dies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    watch_lock_path(workspace_root).write_text("-1\n", encoding="utf-8")
    ready = tmp_path / "ready"
    script = """
import sys, time
from pathlib import Path
from synapse.core.watch.supervisor import WatchLock
lock = WatchLock(Path(sys.argv[1]))
def wait():
    Path(sys.argv[2]).touch()
    time.sleep(60)
    return None
lock._read_owner_pid = wait
lock._reclaim_stale_lock()
"""
    process = subprocess.Popen([sys.executable, "-c", script, str(workspace_root), str(ready)])
    try:
        deadline = time.monotonic() + 10
        while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ready.exists()
    finally:
        process.kill()
        process.wait(timeout=10)

    with WatchLock(workspace_root):
        assert watch_lock_path(workspace_root).read_text().strip() == str(os.getpid())


@pytest.mark.parametrize("fresh_offset", [-1.0, 1.0])
def test_watch_lock_preserves_fresh_empty_owner_but_replaces_old_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fresh_offset: float,
) -> None:
    """PID publication has a grace period without making corrupt locks permanent."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    lock_path = watch_lock_path(workspace_root)
    lock_path.touch()
    fresh_time = time.time() + fresh_offset
    os.utime(lock_path, (fresh_time, fresh_time))

    with pytest.raises(WatchAlreadyRunning, match="owner is initializing"):
        WatchLock(workspace_root).acquire()
    assert lock_path.exists()

    stale_time = time.time() - 60
    os.utime(lock_path, (stale_time, stale_time))
    lock = WatchLock(workspace_root)
    lock.acquire()
    lock.release()


def test_duplicate_foreground_start_does_not_overwrite_live_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed duplicate start leaves the existing daemon status intact."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    lock_path = watch_lock_path(workspace_root)
    lock_path.write_text("12345\n", encoding="utf-8")
    write_watch_status(workspace_root, _status(workspace_root, running=True, pid=12345))
    monkeypatch.setattr("synapse.core.watch.supervisor.pid_is_running", lambda pid: True)

    with pytest.raises(WatchAlreadyRunning):
        run_watch_foreground(workspace_root, once=True)

    assert read_watch_status(workspace_root).running is True


def test_request_watch_stop_is_idempotent_for_absent_and_dead_processes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stop requests normalize missing/dead daemons to stopped status."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()

    missing = request_watch_stop(workspace_root)
    write_watch_status(workspace_root, _status(workspace_root, running=True, pid=999999))
    monkeypatch.setattr("synapse.core.watch.supervisor.pid_is_running", lambda pid: False)
    dead = request_watch_stop(workspace_root)

    assert missing.running is False
    assert dead.running is False
    assert read_watch_status(workspace_root).running is False


@pytest.mark.parametrize("still_running", [False, True])
def test_request_watch_stop_waits_after_windows_access_denied(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    still_running: bool,
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    write_watch_status(workspace_root, _status(workspace_root, running=True, pid=12345))
    platform = SimpleNamespace(platform="win32")
    monkeypatch.setattr("synapse.core.watch.state.sys", platform)
    monkeypatch.setattr("synapse.core.watch.supervisor.sys", platform)
    waits: list[int] = []

    def wait_for_exit(handle: int, timeout: int) -> int:
        waits.append(timeout)
        return 258 if timeout == 0 or still_running else 0

    monkeypatch.setitem(
        sys.modules,
        "_winapi",
        SimpleNamespace(
            SYNCHRONIZE=0x100000,
            WAIT_TIMEOUT=258,
            OpenProcess=lambda access, inherit, pid: 1,
            WaitForSingleObject=wait_for_exit,
            CloseHandle=lambda handle: None,
        ),
    )

    class WindowsAccessDenied(PermissionError):
        winerror = 5

    def deny_stop(pid: int, signal: int) -> None:
        raise WindowsAccessDenied("access denied")

    monkeypatch.setattr("synapse.core.watch.supervisor.os.kill", deny_stop)

    if still_running:
        with pytest.raises(PermissionError, match="access denied"):
            request_watch_stop(workspace_root)
        assert read_watch_status(workspace_root).running is True
    else:
        assert request_watch_stop(workspace_root).running is False
        assert read_watch_status(workspace_root).running is False
    assert waits == [0, 5_000]


def test_targeted_watch_stop_leaves_replacement_status_intact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    write_watch_status(workspace_root, _status(workspace_root, running=True, pid=12345))
    replacement = _status(workspace_root, running=True, pid=54321)
    monkeypatch.setattr("synapse.core.watch.supervisor.pid_is_running", lambda pid: True)

    def exit_before_stop(pid: int, signal: int) -> None:
        write_watch_status(workspace_root, replacement)
        raise ProcessLookupError

    monkeypatch.setattr("synapse.core.watch.supervisor.os.kill", exit_before_stop)

    assert request_watch_stop(workspace_root, expected_pid=12345) == replacement
    assert read_watch_status(workspace_root) == replacement


def test_request_watch_stop_signals_live_process_without_marking_stopped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Live stop requests stay advisory until the daemon writes its final status."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    write_watch_status(workspace_root, _status(workspace_root, running=True, pid=12345))
    seen: dict[str, int] = {}
    monkeypatch.setattr("synapse.core.watch.supervisor.pid_is_running", lambda pid: True)
    monkeypatch.setattr(
        "synapse.core.watch.supervisor.os.kill",
        lambda pid, sig: seen.update(pid=pid),
    )

    replacement = request_watch_stop(workspace_root, expected_pid=11111)
    assert replacement.pid == 12345
    assert seen == {}

    status = request_watch_stop(workspace_root)
    assert status.running is True
    assert seen == {"pid": 12345}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows reader sharing mode")
def test_watch_status_can_replace_snapshot_after_windows_reader_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    write_watch_status(tmp_path, _status(tmp_path, running=False))
    current = _status(tmp_path, running=True, pid=os.getpid())
    replace = os.replace
    first = True

    def overlap_reader(source: Path, target: Path) -> None:
        nonlocal first
        if first:
            first = False
            with target.open("rb"):
                replace(source, target)
        else:
            replace(source, target)

    monkeypatch.setattr(os, "replace", overlap_reader)
    write_watch_status(tmp_path, current)
    assert not first
    assert read_watch_status(tmp_path) == current


@pytest.mark.parametrize(("code", "failures"), [(5, 1), (32, 1), (5, 6), (None, 1)])
def test_watch_status_retries_only_transient_windows_denials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int | None, failures: int
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    previous = _status(tmp_path, running=False)
    current = _status(tmp_path, running=True, pid=os.getpid())
    write_watch_status(tmp_path, previous)
    replace = os.replace
    calls = 0

    class Denied(PermissionError):
        winerror = code

    def busy(source: Path, target: Path) -> None:
        nonlocal calls
        calls += 1
        if calls <= failures:
            assert read_watch_status(tmp_path) == previous
            raise Denied("open reader")
        replace(source, target)

    monkeypatch.setattr(os, "replace", busy)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    if code is None or failures == 6:
        with pytest.raises(Denied):
            write_watch_status(tmp_path, current)
        assert calls == failures
        assert read_watch_status(tmp_path) == previous
    else:
        write_watch_status(tmp_path, current)
        assert calls == failures + 1
        assert read_watch_status(tmp_path) == current


def test_watch_status_payload_marks_dead_running_status_as_stopped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Read-only status payloads do not report stale PIDs as running."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    workspace_root.mkdir()
    write_watch_status(workspace_root, _status(workspace_root, running=True, pid=999999))

    payload = watch_status_payload(workspace_root)

    assert payload["running"] is False
    assert payload["pending"] == 0
    assert isinstance(payload["staleness_seconds"], int)


def test_pid_is_running_checks_live_and_exited_subprocess() -> None:
    with subprocess.Popen(
        [sys.executable, "-c", "import sys; sys.stdin.read(); print('complete')"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        assert pid_is_running(process.pid)
        output, _ = process.communicate(input="", timeout=10)
        assert output.strip() == "complete"
        assert process.returncode == 0
        assert not pid_is_running(process.pid)


def test_watch_worker_refreshes_repository_map_incrementally(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An applied batch rewrites the stored repository map in the same transaction."""
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data-root"))
    workspace_root = tmp_path / "workspace"
    (workspace_root / "app").mkdir(parents=True)
    (workspace_root / "app" / "main.py").write_text("def main():\n    return 1\n", encoding="utf-8")
    worker = WatchWorker(workspace_root)
    worker.apply_batch(reindex_paths=["app/main.py"], remove_paths=[])

    index = SymbolIndex(db_path(workspace_root))
    with index.read_session() as reads:
        first_map = load_repo_map(reads)
    assert first_map is not None
    assert {area.path for area in first_map.areas} == {"app"}

    (workspace_root / "core").mkdir()
    (workspace_root / "core" / "store.py").write_text(
        "class Store:\n    def get(self):\n        return 1\n", encoding="utf-8"
    )
    worker.apply_batch(reindex_paths=["core/store.py"], remove_paths=[])
    with index.read_session() as reads:
        second_map = load_repo_map(reads)
    assert second_map is not None
    assert {area.path for area in second_map.areas} == {"app", "core"}

    empty = worker.apply_batch(reindex_paths=[], remove_paths=[])
    assert empty.indexed_files == 0
    with index.read_session() as reads:
        third_map = load_repo_map(reads)
    assert third_map == second_map


def test_watch_reuses_only_valid_maps_with_identical_graphs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    target = root / "sample.py"
    worker = WatchWorker(root)

    def update(value: int) -> None:
        target.write_text(f"def helper():\n    return {value}\n")
        result = worker.apply_batch(reindex_paths=["sample.py"], remove_paths=[])
        assert result.indexed_files == 1

    update(1)
    with monkeypatch.context() as scoped:
        scoped.setattr(SymbolIndex, "symbol_name_index", lambda *a, **kw: pytest.fail("fallback"))
        scoped.setattr("synapse.core.watch.worker.refresh_repo_map", lambda *a: pytest.fail("map"))
        update(2)
    with worker.index.transaction() as connection:
        connection.execute("UPDATE index_meta SET value = 'broken' WHERE key = 'repo_map'")
    update(3)
    with worker.index.read_session() as reads:
        assert load_repo_map(reads) == compute_repo_map(reads)


def test_watch_map_tracks_dependent_export_and_caller_body_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    (root / "app").mkdir(parents=True)
    (root / "lib").mkdir()
    caller, target = root / "app/main.ts", root / "lib/lib.ts"
    caller.write_text("import {run} from '../lib/lib.js';\nfunction go(){\n    run()\n}")
    exported = "export function run(){}\n"
    target.write_text(exported)
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=["app/main.ts", "lib/lib.ts"], remove_paths=[])
    with worker.index.read_session() as reads:
        original = load_repo_map(reads)
        assert original and original.bridges
        graph = reads.file_graph("lib/lib.ts")

    # The assignment changes export eligibility without changing the target graph.
    target.write_text(exported + "run = other;")
    worker.apply_batch(reindex_paths=["lib/lib.ts"], remove_paths=[])
    with worker.index.read_session() as reads:
        assert reads.file_graph("lib/lib.ts") == graph
        updated = load_repo_map(reads)
        assert updated == compute_repo_map(reads)
        assert updated and not updated.bridges

    target.write_text(exported)
    worker.apply_batch(reindex_paths=["lib/lib.ts"], remove_paths=[])
    with worker.index.read_session() as reads:
        assert load_repo_map(reads) == original
        symbols, relations = reads.file_graph("app/main.ts")

    caller.write_text("import {run} from '../lib/lib.js';\nfunction go(){\n    alt()\n}")
    worker.apply_batch(reindex_paths=["app/main.ts"], remove_paths=[])
    with worker.index.read_session() as reads:
        new_symbols, new_relations = reads.file_graph("app/main.ts")
        assert symbols == new_symbols and relations != new_relations
        updated = load_repo_map(reads)
        assert updated == compute_repo_map(reads)
        assert updated and not updated.bridges


def test_watch_map_tracks_file_membership_even_without_graph_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    target = root / "empty.py"
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=[], remove_paths=[])
    for exists in (True, False):
        if exists:
            target.write_text("# no declarations\n")
        else:
            target.unlink()
        worker.apply_batch(reindex_paths=["empty.py"], remove_paths=[])
        with worker.index.read_session() as reads:
            stored = load_repo_map(reads)
            assert stored == compute_repo_map(reads)
            assert stored and bool(stored.areas) == exists


def test_watch_status_retries_windows_open_during_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from synapse.core import workspace
    from synapse.core.watch.state import default_watch_status, read_watch_status, write_watch_status

    status = replace(default_watch_status(tmp_path), running=True)
    write_watch_status(tmp_path, status)
    real_read = Path.read_text
    attempts = 0

    def read(path: Path, *, encoding: str) -> str:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise PermissionError(errno.EACCES, "busy")
        return real_read(path, encoding=encoding)

    monkeypatch.setattr(workspace, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(Path, "read_text", read)
    assert read_watch_status(tmp_path).running
    assert attempts == 2


@pytest.mark.parametrize("with_stamps", [True, False])
def test_file_vanishing_after_enumeration_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_stamps: bool
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    source = root / "generated.py"
    source.write_text("def transient(): pass\n")
    sweep = PollingSweep(600)
    if not with_stamps:
        sweep.stamps = None
    assert sweep.poll(root)
    index = SymbolIndex(db_path(root))
    assert index.search_symbols("transient")

    def entries(workspace: Path) -> Iterator[tuple[Path, str, str]]:
        for entry in iter_source_entries(workspace):
            if entry[0] == source:
                source.unlink()
            yield entry

    (root / "kept.py").write_text("def retained(): pass\n")
    monkeypatch.setattr("synapse.core.watch.reconcile.iter_source_entries", entries)
    assert sweep.poll(root)
    assert not index.search_symbols("transient")
    assert index.search_symbols("retained")
    assert not sweep.stamps or "generated.py" not in sweep.stamps


def test_poll_rechecks_membership_hash_and_replaced_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    source = root / "example.py"
    source.write_text("def alpha(): pass\n")
    sweep = PollingSweep(600)
    reads = 0

    def count(data: bytes) -> str:
        nonlocal reads
        reads += 1
        return calculate_source_hash(data)

    monkeypatch.setattr("synapse.core.watch.reconcile.hash_source", count)
    sweep.poll(root)
    sweep.poll(root)
    assert reads == (1 if os.name == "posix" else 2)
    index = SymbolIndex(db_path(root))
    assert index.search_symbols("alpha")
    stamp = source.stat().st_mtime_ns
    replacement = root / "replacement"
    replacement.write_text("def bravo(): pass\n")
    os.utime(replacement, ns=(stamp, stamp))
    replacement.replace(source)
    sweep.poll(root)
    assert index.search_symbols("bravo") and not index.search_symbols("alpha")
    (root / ".synapseignore").write_text("example.py\n")
    sweep.poll(root)
    assert not index.list_indexed_files() and not sweep.stamps
    (root / ".synapseignore").unlink()
    sweep.poll(root)
    assert index.search_symbols("bravo")


@pytest.mark.skipif(os.name != "posix", reason="POSIX file stamps only")
def test_periodic_hash_corrects_invisible_edit_and_index_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    source = root / "example.py"
    source.write_text("def alpha(): pass\n")
    sweep = PollingSweep(600)
    sweep.poll(root)
    index = SymbolIndex(db_path(root))
    original = source.stat()
    stat = Path.stat

    def frozen(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        return original if path == source else stat(path, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", frozen)
    source.write_text("def bravo(): pass\n")
    sweep.poll(root)
    assert index.search_symbols("alpha")
    sweep.deadline = 0
    sweep.poll(root)
    assert index.search_symbols("bravo") and not index.search_symbols("alpha")
    source.write_text("def alpha(): pass\n")
    reconcile_workspace(root)
    assert index.search_symbols("alpha")
    source.write_text("def bravo(): pass\n")
    sweep.poll(root)
    assert index.search_symbols("bravo") and not index.search_symbols("alpha")
