"""Regression probes for the private worktree experiment."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from research.engine.worktree_seed import seed, verify
from synapse.core.indexing import REFERENCE_FINGERPRINT_KEY, index_workspace
from synapse.core.workspace import db_path


@pytest.fixture
def roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    donor = tmp_path / "source"
    donor.mkdir()
    (donor / "old.py").write_text("def old(): pass\n")
    (donor / "main.py").write_text("from old import old\n\ndef caller(): old()\n")
    (donor / "lib.py").write_text("def original(): pass\n")
    target = shutil.copytree(donor, tmp_path / "target")
    assert index_workspace(donor, force=True).indexed_files == 3
    return donor, target


def test_branch_move_preserves_donor_and_matches_cold(roots: tuple[Path, Path]) -> None:
    donor, target = roots
    original = verify(donor)
    (target / "old.py").rename(target / "new.py")
    (target / "lib.py").write_text("def seedprobe(): pass\n")
    seed(db_path(donor), target)
    with pytest.raises(FileExistsError):
        seed(db_path(donor), target)
    result = index_workspace(target)
    assert (result.skipped_files, result.indexed_files, result.removed_files) == (1, 2, 1)
    incremental = verify(target)
    assert incremental["graph"] != original["graph"]
    assert index_workspace(target, force=True).indexed_files == 3
    assert verify(target) == incremental
    assert verify(donor) == original


def test_stale_wal_snapshot_forces_rebuild(roots: tuple[Path, Path]) -> None:
    donor, target = roots
    original = verify(donor)
    with closing(sqlite3.connect(db_path(donor))) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        writer.execute("PRAGMA wal_autocheckpoint=0")
        with writer:
            writer.execute(
                "UPDATE index_meta SET value='stale' WHERE key=?", (REFERENCE_FINGERPRINT_KEY,)
            )
            writer.execute("DELETE FROM relations")
        seed(db_path(donor), target)
    with closing(sqlite3.connect(db_path(target))) as copy:
        assert copy.execute("SELECT COUNT(*) FROM relations").fetchone() == (0,)
    result = index_workspace(target)
    assert result.indexed_files == 3 and result.skipped_files == 0
    assert verify(target) == original


def test_unmodified_backup_retains_old_paths(roots: tuple[Path, Path]) -> None:
    donor, target = roots
    with (
        closing(sqlite3.connect(db_path(donor))) as source,
        closing(sqlite3.connect(db_path(target))) as copy,
    ):
        source.backup(copy)
    assert index_workspace(target).skipped_files == 3
    with closing(sqlite3.connect(db_path(target))) as copy:
        assert copy.execute("SELECT DISTINCT project_root FROM files").fetchall() == [
            (str(donor.resolve()),)
        ]


def test_matching_fingerprint_alone_cannot_validate_donor(roots: tuple[Path, Path]) -> None:
    donor, target = roots
    original = verify(donor)
    with closing(sqlite3.connect(db_path(donor))) as writer, writer:
        writer.execute("DELETE FROM relations")
    seed(db_path(donor), target)
    assert index_workspace(target).skipped_files == 3
    assert verify(target)["graph"] != original["graph"]
    assert index_workspace(target, force=True).indexed_files == 3
    assert verify(target) == original
