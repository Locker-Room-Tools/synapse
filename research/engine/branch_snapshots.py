"""Offline return-to-branch experiment. Never restore over a live workspace."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from research.engine.worktree_seed import change_branch, git, verify
from synapse.core.index.schema import cleanup_database_files
from synapse.core.indexing import index_workspace, worktrees
from synapse.core.watch import reconcile_workspace
from synapse.core.workspace import db_path, read_metadata, write_metadata


def _tree(root: Path) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.check_output(
        ["git", "rev-parse", "--verify", "HEAD^{tree}"], cwd=root, env=env, text=True
    ).strip()


@dataclass(frozen=True, slots=True)
class Snapshot:
    database: Path
    tree: str
    languages: list[str]
    stamp: dict[str, str]

    @classmethod
    def capture(cls, root: Path, destination: Path, limit: int) -> "Snapshot | None":
        """Capture a single certified baseline from the disposable main checkout."""
        metadata = read_metadata(root)
        if not metadata or destination.exists():
            return None
        try:
            stamp = worktrees._read_stamp(root, metadata.languages)
        except (OSError, ValueError):
            return None
        if not stamp or "sha256" not in stamp:
            return None
        with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as source:
            pages = source.execute("PRAGMA page_count").fetchone()[0]
            size = source.execute("PRAGMA page_size").fetchone()[0]
            if pages * size > limit:
                return None
            with closing(sqlite3.connect(destination)) as copy:
                source.backup(copy)
        if destination.stat().st_size > limit or worktrees._digest(destination) != stamp["sha256"]:
            destination.unlink()
            return None
        return cls(destination, _tree(root), metadata.languages, stamp)

    def restore(self, root: Path) -> bool:
        """Only use a new, empty store. Reconcile all files, including untracked ones."""
        target = db_path(root)
        if target.exists() or _tree(root) != self.tree:
            return False
        for key, value in worktrees._compatibility(root, self.languages).items():
            if self.stamp.get(key) != value:
                return False
        try:
            shutil.copyfile(self.database, target)
            valid = worktrees._digest(target) == self.stamp["sha256"]
        except (OSError, ValueError):
            valid = False
        if not valid:
            target.unlink(missing_ok=True)
            return False
        worktrees.publish_seed_stamp(root, self.stamp)
        write_metadata(root, last_indexed_at=None, languages=self.languages)
        reconcile_workspace(root)
        if _tree(root) != self.tree:
            cleanup_database_files(target)
            return False
        return True


def benchmark(source: Path, limit: int) -> None:
    if any(p.is_symlink() for p in source.rglob("*")):
        raise ValueError("Provide a regular-file snapshot")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        root = shutil.copytree(source, base / "repo", ignore=shutil.ignore_patterns(".git"))
        git(root, "init", "-q", "--template=", "-b", "original")
        git(root, "add", "-f", "-A")
        git(root, "commit", "-qm", "Original")
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "mutable")):
            stats = index_workspace(root, force=True)
            assert stats.total_files and not stats.failed_files
            expected = verify(root)
            with closing(sqlite3.connect(db_path(root))) as db:
                paths = [r[0] for r in db.execute("SELECT path FROM files ORDER BY path")]
            path = sorted(paths, key=lambda p: (root / p).stat().st_size)[len(paths) // 2]
            edited = root / path
            start = process_time()
            snap = Snapshot.capture(root, base / "snapshot.sqlite", limit)
            capture_cpu = process_time() - start
            if snap is None:
                print(json.dumps(dict(project=source.name, skipped="size or checksum")), flush=True)
                return
            size = snap.database.stat().st_size
            for case in ("small", "move", "dirty"):
                if case == "dirty":
                    git(root, "switch", "-q", "move")
                else:
                    git(root, "switch", "-qc", case)
                    if case == "small":
                        edited.write_bytes(edited.read_bytes() + b"\n")
                        git(root, "commit", "-qam", "Local edit")
                    else:
                        change_branch(root, root)
                reconcile_workspace(root)
                assert _tree(root) != snap.tree
                if case == "dirty":
                    git(root, "switch", "-q", "--detach", "original")
                    edited.write_bytes(edited.read_bytes() + b"\n")
                    git(root, "add", "-f", "--", path)
                    edited.write_bytes(edited.read_bytes() + b"\n")
                    untracked = root / ("untracked_probe" + edited.suffix)
                    assert not untracked.exists()
                    untracked.write_text(
                        {
                            ".py": "def branch_probe(): return 42\n",
                            ".go": "package probe\nfunc BranchProbe() int { return 42 }\n",
                            ".cs": "internal class BranchProbe {}\n",
                            ".rs": "fn branch_probe() -> i32 { 42 }\n",
                            ".ts": "export function branchProbe() { return 42; }\n",
                        }[edited.suffix]
                    )
                    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "forced")):
                        assert not index_workspace(root, force=True).failed_files
                        expected = verify(root)
                else:
                    git(root, "switch", "-q", "original")
                for restore in (True, False) if case == "move" else (False, True):
                    data = base / ("restore-" + case) if restore else base / "mutable"
                    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)):
                        wall, cpu = perf_counter(), process_time()
                        if restore:
                            assert snap.restore(root)
                        else:
                            reconcile_workspace(root)
                        used, elapsed = process_time() - cpu, perf_counter() - wall
                        actual = verify(root)
                        assert actual == expected, (
                            case,
                            restore,
                            [k for k in expected if actual[k] != expected[k]],
                        )
                        print(
                            json.dumps(
                                dict(
                                    project=source.name,
                                    case=case,
                                    restore=restore,
                                    cpu=used,
                                    wall=elapsed,
                                    snapshot_bytes=size,
                                    capture_cpu=capture_cpu,
                                    active_bytes=db_path(root).stat().st_size,
                                )
                            ),
                            flush=True,
                        )
                    if restore:
                        shutil.rmtree(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path, nargs="+")
    parser.add_argument("--max-mib", type=int, default=128)
    args = parser.parse_args()
    with patch.dict(os.environ, SYNAPSE_NO_IGNORE_BOOTSTRAP="1", SYNAPSE_WORKTREE_REUSE="1"):
        for project in args.snapshots:
            benchmark(project, args.max_mib * 1024 * 1024)
