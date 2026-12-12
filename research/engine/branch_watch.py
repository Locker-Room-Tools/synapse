"""Measure production branch sweeps against ordinary reconciliation on identical inputs."""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from research.engine.worktree_seed import change_branch, git, verify
from synapse.core.cache import list_indexes
from synapse.core.indexing import index_workspace
from synapse.core.watch import reconcile_workspace
from synapse.core.watch.reconcile import reconcile_branch_change
from synapse.core.watch.supervisor import WatchLock
from synapse.core.workspace import db_path


def benchmark(source: Path) -> None:
    if any(p.is_symlink() for p in source.rglob("*")):
        raise ValueError("Provide a regular-file snapshot")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        root = shutil.copytree(source, base / "repo", ignore=shutil.ignore_patterns(".git"))
        git(root, "init", "-q", "--template=", "-b", "original")
        git(root, "add", "-f", "-A")
        git(root, "commit", "-qm", "Original")
        for store in ("ordinary", "snapshot"):
            with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / store)):
                stats = index_workspace(root, force=True)
                assert stats.total_files and not stats.failed_files
        git(root, "switch", "-qc", "move")
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "ordinary")):
            with closing(sqlite3.connect(db_path(root))) as conn:
                paths = [row[0] for row in conn.execute("SELECT path FROM files ORDER BY path")]
                edited = (
                    root / sorted(paths, key=lambda p: (root / p).stat().st_size)[len(paths) // 2]
                )
            change_branch(root, root)
        previous = "original"
        for step, current in enumerate(
            ("move", "original", "move", "original", "move", "original")
        ):
            git(root, "switch", "-q", current)
            if step == 5:
                edited.write_bytes(edited.read_bytes() + b"\n")
                git(root, "add", "-f", "--", edited.relative_to(root).as_posix())
                edited.write_bytes(edited.read_bytes() + b"\n")
                extra = root / ("branch_untracked" + edited.suffix)
                assert not extra.exists()
                extra.write_bytes(edited.read_bytes())
            if step in (0, 1, 5):
                with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "reference")):
                    index_workspace(root, force=True)
                    reference = verify(root)
                    if step == 0:
                        moved = reference
                    else:
                        original = reference
            record: dict[str, object] = dict(project=source.name, step=step, branch=current)
            for store in ("ordinary", "snapshot"):
                with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / store)), WatchLock(root):
                    wall = perf_counter()
                    cpu = process_time()
                    hit = False
                    if store == "snapshot":
                        hit = reconcile_branch_change(
                            root, "refs/heads/" + previous, "refs/heads/" + current
                        )
                    else:
                        reconcile_workspace(root)
                    record[store] = [
                        round(1000 * (process_time() - cpu), 2),
                        round(1000 * (perf_counter() - wall), 2),
                    ]
                    if store == "snapshot":
                        record.update(
                            hit=hit, bytes=sum(e.size_bytes for e in list_indexes() if e.snapshot)
                        )
                    actual = verify(root)
                    expected = moved if current == "move" else original
                    assert actual == expected, (
                        record,
                        store,
                        [k for k in actual if actual[k] != expected[k]],
                    )
            print(json.dumps(record), flush=True)
            previous = current


if __name__ == "__main__":
    for repo in sys.argv[1:]:
        benchmark(Path(repo))
