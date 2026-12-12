"""Guards for the isolated branch snapshot experiment."""

import shutil
from pathlib import Path
from unittest.mock import patch

import pytest

from research.engine import branch_snapshots
from research.engine.branch_snapshots import Snapshot
from research.engine.worktree_seed import git, verify
from synapse.core.indexing import index_workspace
from synapse.core.watch import reconcile_workspace
from synapse.core.workspace import db_path


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if not shutil.which("git"):
        pytest.skip("Git unavailable")
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    monkeypatch.setenv("SYNAPSE_WORKTREE_REUSE", "1")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "--template=", "-b", "original")
    (root / "a.py").write_text("def before(): pass\n")
    (root / "b.py").write_text("def existing(): pass\n")
    git(root, "add", "-f", "-A")
    git(root, "commit", "-qm", "Initial")
    assert index_workspace(root, force=True).indexed_files == 2
    return root


def test_snapshot_bound_identity_and_corruption(
    checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "return.sqlite"
    assert Snapshot.capture(checkout, database, 1) is None
    assert not database.exists()
    snap = Snapshot.capture(checkout, database, 2**24)
    assert snap
    assert not snap.restore(checkout)
    other = tmp_path / "linked"
    git(checkout, "worktree", "add", "-qb", "new", str(other))
    assert not snap.restore(other)
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "private"))
    (checkout / "a.py").write_text("def replacement(): pass\n")
    git(checkout, "commit", "-qam", "Changed tree on the same branch")
    assert not snap.restore(checkout)
    git(checkout, "switch", "-q", "--detach", "HEAD~1")
    with database.open("ab") as stream:
        stream.write(b"damage")
    assert not snap.restore(checkout)
    assert not db_path(checkout).exists()
    database.write_bytes(b"partial")
    assert not snap.restore(checkout)
    assert not db_path(checkout).exists()


def test_detached_dirty_return_obeys_current_ignores(
    checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snap = Snapshot.capture(checkout, tmp_path / "return.sqlite", 2**24)
    assert snap
    git(checkout, "switch", "-q", "--detach", "HEAD")
    (checkout / "a.py").write_text("def staged(): pass\n")
    git(checkout, "add", "a.py")
    (checkout / "a.py").write_text("def unstaged(): pass\n")
    (checkout / "new.py").write_text("def untracked(): pass\n")
    (checkout / ".synapseignore").write_text("b.py\n")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "private"))
    assert snap.restore(checkout)
    actual = verify(checkout)
    assert index_workspace(checkout, force=True).indexed_files == 2
    assert verify(checkout) == actual


def test_reset_and_branch_recreation_follow_tree_not_name(
    checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot = Snapshot.capture(checkout, tmp_path / "original.sqlite", 2**24)
    assert snapshot
    original = verify(checkout)
    git(checkout, "switch", "-qc", "recreated")
    (checkout / "a.py").write_text("def later(): pass\n")
    git(checkout, "commit", "-qam", "Later")
    git(checkout, "branch", "-D", "original")
    git(checkout, "switch", "-qc", "original")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "private"))
    assert not snapshot.restore(checkout)
    git(checkout, "reset", "-q", "--hard", "HEAD~1")
    assert snapshot.restore(checkout)
    assert verify(checkout) == original


def test_switch_after_reconciliation_discards_private_copy(
    checkout: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot = Snapshot.capture(checkout, tmp_path / "old.sqlite", 2**24)
    assert snapshot
    git(checkout, "switch", "-qc", "alternate")
    (checkout / "a.py").write_text("def alternate(): pass\n")
    git(checkout, "commit", "-qam", "Alternate tree")
    git(checkout, "switch", "-q", "original")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "isolated"))

    def change_after_scan(root: Path) -> None:
        reconcile_workspace(root)
        git(root, "switch", "-q", "alternate")

    with patch.object(branch_snapshots, "reconcile_workspace", change_after_scan):
        assert not snapshot.restore(checkout)
    assert not db_path(checkout).exists()
    assert index_workspace(checkout).indexed_files == 2
    current = verify(checkout)
    index_workspace(checkout, force=True)
    assert verify(checkout) == current
