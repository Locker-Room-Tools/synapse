"""Branch transitions with a real Git checkout and an isolated SQLite store."""

import os
import shutil
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest

from synapse.core import cache
from synapse.core.indexing import branches, index_workspace, worktrees
from synapse.core.watch import WatchStatus, reconcile_workspace, supervisor
from synapse.core.watch.reconcile import reconcile_branch_change
from synapse.core.watch.state import write_watch_status
from synapse.core.workspace import data_dir_path, db_file_path

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="Git required")
MAIN = "refs/heads/main"
TOPIC = "refs/heads/topic"


def git(root: Path, *args: str) -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
        cwd=root,
        env=env,
        check=True,
        capture_output=True,
    ).stdout


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("SYNAPSE_BRANCH_SNAPSHOTS", raising=False)
    monkeypatch.delenv("SYNAPSE_WORKTREE_REUSE", raising=False)
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "--template=", "-b", "main")
    (root / "lib.py").write_text("def helper(): return 1\n")
    (root / "call.py").write_text("from lib import helper\ndef caller(): return helper()\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "initial")
    (root / "private.py").write_text("def obsolete_local(): return 0\n")
    (root / "deleted.py").write_text("def deleted(): pass\n")
    index_workspace(root, force=True)
    assert branches.branch_ref(root) == MAIN
    git(root, "switch", "-qc", "topic")
    git(root, "mv", "lib.py", "other.py")
    git(root, "commit", "-qm", "move")
    assert branches.branch_ref(root) == TOPIC
    return root


def copies() -> list[cache.CacheEntry]:
    return [e for e in cache.list_indexes() if e.snapshot]


def names(root: Path) -> set[str]:
    with closing(sqlite3.connect(db_file_path(root))) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM symbols")}


def depart(root: Path) -> Path:
    assert not reconcile_branch_change(root, MAIN, TOPIC)
    (snapshot,) = copies()
    assert snapshot.state == "snapshot"
    return data_dir_path(root) / snapshot.snapshot


def test_restore_obeys_working_directory_and_tree_alias(checkout: Path) -> None:
    root = checkout
    depart(root)
    git(root, "switch", "-qc", "alias", "main")
    (root / "private.py").write_text("def current_local(): return 1\n")
    (root / "deleted.py").unlink()
    (root / "extra.py").write_text("def untracked(): pass\n")
    (root / "lib.py").write_text("def staged(): pass\n")
    git(root, "add", "lib.py")
    (root / "lib.py").write_text("def working(): pass\n")
    assert reconcile_branch_change(root, TOPIC, "refs/heads/alias")
    result = names(root)
    assert {"current_local", "untracked", "working", "caller"} <= result
    assert not result.intersection({"deleted", "obsolete_local", "staged"})
    assert len(copies()) == 2
    assert not list(data_dir_path(root).glob("*.tmp"))
    assert git(root, "show", ":lib.py").splitlines() == [b"def staged(): pass"]
    assert (root / "lib.py").read_text() == "def working(): pass\n"


def test_invalidated_during_restore_never_publishes(checkout: Path) -> None:
    root = checkout
    depart(root)
    git(root, "switch", "-q", "main")
    validate = branches.BranchSeed.validate

    def race(seed: branches.BranchSeed, workspace: Path, files: dict[str, str]) -> None:
        (workspace / "late.py").write_text("def late(): pass\n")
        validate(seed, workspace, files)

    with patch.object(branches.BranchSeed, "validate", race):
        assert not branches.try_branch_switch(root, TOPIC, MAIN)
    assert (root / "late.py").exists()
    assert "late" not in names(root)
    with closing(sqlite3.connect(db_file_path(root))) as conn:
        assert conn.execute("SELECT 1 FROM files WHERE path='other.py'").fetchone()
    reconcile_workspace(root)
    assert "late" in names(root)


def test_same_branch_with_different_tree_misses(checkout: Path) -> None:
    root = checkout
    depart(root)
    git(root, "switch", "-q", "main")
    (root / "lib.py").write_text("def advanced(): pass\n")
    git(root, "commit", "-qam", "advance")
    assert not reconcile_branch_change(root, TOPIC, MAIN)
    assert "advanced" in names(root)


def test_corrupt_copy_cannot_replace_the_index(checkout: Path) -> None:
    root = checkout
    path = depart(root)
    with path.open("ab") as stream:
        stream.write(b"changed")
    git(root, "switch", "-q", "main")
    assert not reconcile_branch_change(root, TOPIC, MAIN)
    assert not path.exists()
    assert "helper" in names(root)
    assert not list(data_dir_path(root).glob("*.tmp"))


def test_no_snapshot_for_small_edit_or_disabled_watch(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout
    git(root, "switch", "-qc", "small", "main")
    (root / "lib.py").write_text("def small(): pass\n")
    with patch.object(branches, "_tree", side_effect=AssertionError):
        assert not reconcile_branch_change(root, MAIN, "refs/heads/small")
    assert "small" in names(root) and not copies()
    (root / ".git/index.lock").touch()
    assert branches.branch_ref(root) is None
    (root / ".git/index.lock").unlink()
    monkeypatch.setenv("SYNAPSE_BRANCH_SNAPSHOTS", "0")
    assert branches.branch_ref(root) is None
    monkeypatch.delenv("SYNAPSE_BRANCH_SNAPSHOTS")
    git(root, "switch", "--detach", "-q")
    assert branches.branch_ref(root) is None


def test_cache_budget_protects_active_index_and_rechecks_snapshot(checkout: Path) -> None:
    root = checkout
    path = depart(root)
    (index,) = [e for e in cache.list_indexes() if not e.snapshot]

    def plan() -> cache.CacheEntry:
        (victim,) = [
            e
            for e in cache.plan_eviction(
                cache.list_indexes(), max_bytes=index.size_bytes, protected=index.workspace_id
            )
            if e.eligible
        ]
        assert victim.snapshot == path.name
        return victim

    old = plan()
    os.utime(path, ns=(old.last_used_ns + 10**9,) * 2)
    assert not cache.prune_index(old)
    assert cache.prune_index(plan())
    assert not path.exists() and db_file_path(root).exists()


def test_lru_retains_only_two_copies_and_ignores_links(checkout: Path) -> None:
    root = checkout
    first = depart(root)
    os.utime(first, (1, 1))
    git(root, "switch", "-qc", "third")
    git(root, "mv", "other.py", "third.py")
    git(root, "commit", "-qm", "third")
    assert not reconcile_branch_change(root, TOPIC, "refs/heads/third")
    git(root, "switch", "-q", "topic")
    assert reconcile_branch_change(root, "refs/heads/third", TOPIC)
    assert not first.exists() and len(copies()) == 2
    first.hardlink_to(db_file_path(root))
    assert len(copies()) == 2
    assert first.samefile(db_file_path(root))


def test_oversize_or_unverified_live_index_is_not_cached(checkout: Path) -> None:
    root = checkout
    with patch.object(branches, "_MAX_BYTES", 1):
        assert not branches.try_branch_switch(root, MAIN, TOPIC)
        assert not copies()
    with closing(sqlite3.connect(db_file_path(root))) as conn:
        conn.execute("UPDATE symbols SET name='wrong'")
        conn.commit()
    assert not branches.try_branch_switch(root, MAIN, TOPIC)
    assert not copies()


def test_foreground_watch_tracks_branches_and_new_ignores(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = checkout
    git(root, "switch", "-q", "main")
    stopped = Event()
    sweeps: set[str] = set()

    def change_after_sweep(path: Path, status: WatchStatus) -> None:
        write_watch_status(path, status)
        if (
            not status.running
            or not status.last_full_sweep_ts
            or status.last_full_sweep_ts in sweeps
        ):
            return
        sweeps.add(status.last_full_sweep_ts)
        if len(sweeps) == 1:
            git(root, "switch", "-q", "topic")
        elif len(sweeps) == 2:
            git(root, "switch", "-q", "main")
            (root / ".synapseignore").write_text("private.py\n")
        else:
            stopped.set()

    monkeypatch.setattr(supervisor, "write_watch_status", change_after_sweep)
    with patch.object(
        supervisor, "reconcile_branch_change", wraps=reconcile_branch_change
    ) as switch:
        supervisor.run_watch_foreground(root, poll_interval_s=1, stop_event=stopped)
        assert switch.call_count == 2
    assert len(copies()) == 2
    assert "obsolete_local" not in names(root)
    assert (root / "private.py").exists()


def test_admission_respects_global_capacity(checkout: Path) -> None:
    root = checkout
    cache.CachePolicy(max_gb=1).save()
    with patch.object(
        cache, "list_indexes", return_value=[cache.CacheEntry("other", None, 10**9, 0, "active")]
    ):
        assert not branches.try_branch_switch(root, MAIN, TOPIC)
    assert not copies()
    assert db_file_path(root).exists()


def test_idle_hint_survives_branch_deletion_and_is_consumed_once(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from synapse.core.watch import read_watch_status, watch_status_payload

    root = checkout
    depart(root)
    monkeypatch.setenv(supervisor.AUTO_WATCH_ENV, "1")
    monkeypatch.setenv("SYNAPSE_WATCH_IDLE_HOURS", "1")
    with patch.object(supervisor, "_idle", return_value=True):
        status = supervisor.run_watch_foreground(root, poll_interval_s=1)
    hint = branches.IdleBranch.parse(status.idle_branch)
    assert hint and hint.matches(TOPIC)
    assert "idle_branch" not in watch_status_payload(root)
    assert status.idle_branch and "topic" not in status.idle_branch
    git(root, "switch", "-q", "main")
    git(root, "branch", "-D", "topic")
    (root / "deleted.py").unlink()
    (root / "private.py").write_text("def awake(): pass\n")
    with patch.object(
        branches.BranchSeed, "validate", autospec=True, side_effect=branches.BranchSeed.validate
    ) as validate:
        supervisor.run_watch_foreground(root, once=True)
        validate.assert_called_once()
    assert len(copies()) == 2
    assert "awake" in names(root)
    assert not {"obsolete_local", "deleted"} & names(root)
    assert read_watch_status(root).idle_branch is None


@pytest.mark.parametrize(
    "token", [None, "refs/heads/main", "x" * 200, ":".join(["a" * 16, "b" * 41, "c" * 64])]
)
def test_bad_idle_hints_are_ignored(token: str | None) -> None:
    assert branches.IdleBranch.parse(token) is None


def test_stale_idle_hint_cannot_certify_another_index(checkout: Path) -> None:
    root = checkout
    depart(root)
    hint = branches.IdleBranch.parse(branches.idle_hint(root, TOPIC))
    assert hint is not None
    (root / "late.py").write_text("def late():pass\n")
    reconcile_workspace(root)
    git(root, "switch", "-q", "main")
    assert reconcile_branch_change(root, hint, MAIN)
    assert len(copies()) == 1
    assert "late" in names(root)


def test_tiny_independent_moves_and_additions_skip_snapshots(checkout: Path) -> None:
    root = checkout
    git(root, "switch", "-qc", "tiny", "main")
    (root / "private.py").rename(root / "local.py")
    with patch.object(branches, "_tree", side_effect=AssertionError):
        assert not reconcile_branch_change(root, MAIN, "refs/heads/tiny")
        for i in range(8):
            (root / f"added{i}.py").write_text(f"def solo_{i}(): pass\n")
        assert not reconcile_branch_change(root, "refs/heads/tiny", MAIN)
    assert "solo_7" in names(root)
    assert not copies()


def test_restore_without_clone_keeps_snapshot_private(checkout: Path) -> None:
    root = checkout
    snapshot = depart(root)
    data = snapshot.read_bytes()
    git(root, "switch", "-q", "main")
    (root / "private.py").write_text("def private_change(): pass\n")
    with patch.object(branches, "clone_snapshot", return_value=False) as clone:
        assert reconcile_branch_change(root, TOPIC, MAIN)
        clone.assert_called_once()
    assert snapshot.read_bytes() == data
    assert "private_change" in names(root)


def test_branch_returns_across_language_changes(checkout: Path) -> None:
    from tree_sitter_language_pack import downloaded_languages

    if "go" not in downloaded_languages():
        pytest.skip("Go grammar required")
    root = checkout
    (root / "extra.go").write_text("package extra\nfunc OnlyHere() {}\n")
    git(root, "add", "extra.go")
    git(root, "commit", "-qm", "add Go")
    depart(root)
    assert "OnlyHere" in names(root)
    git(root, "switch", "-q", "main")
    assert reconcile_branch_change(root, TOPIC, MAIN)
    assert "OnlyHere" not in names(root)
    git(root, "switch", "-q", "topic")
    assert reconcile_branch_change(root, MAIN, TOPIC)
    assert "OnlyHere" in names(root)


def test_grammar_identity_mismatch_disallows_snapshot(checkout: Path) -> None:
    root = checkout
    depart(root)
    git(root, "switch", "-q", "main")
    with patch.object(worktrees, "grammar_fingerprint", return_value="stale"):
        assert not reconcile_branch_change(root, TOPIC, MAIN)
    assert "helper" in names(root)
