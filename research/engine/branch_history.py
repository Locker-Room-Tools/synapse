"""Replay pairs of real local Git revisions in disposable checkout and cache directories."""

import json
import os
import sys
import tempfile
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from research.engine.worktree_seed import git, verify
from synapse.core.cache import list_indexes
from synapse.core.indexing import index_workspace
from synapse.core.watch import reconcile_workspace
from synapse.core.watch.reconcile import reconcile_branch_change
from synapse.core.watch.supervisor import WatchLock


def replay(repository: Path, left: str, right: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        root = base / "checkout"
        git(
            base,
            "clone",
            "--local",
            "--no-hardlinks",
            "--no-checkout",
            "--template=",
            "--quiet",
            "--",
            str(repository.resolve()),
            str(root),
        )
        expected = {}
        for name, revision in (("after", right), ("before", left)):
            git(root, "switch", "-qc", name, revision)
            with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "reference")):
                stats = index_workspace(root, force=True)
                assert stats.total_files and not stats.failed_files
                expected[name] = verify(root)
        for store in ("ordinary", "snapshot"):
            with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / store)):
                index_workspace(root, force=True)
        previous = "before"
        for step, current in enumerate(("after", "before", "after", "before")):
            git(root, "switch", "-q", current)
            record: dict[str, object] = dict(left=left, right=right, step=step)
            for store in ("ordinary", "snapshot"):
                with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / store)), WatchLock(root):
                    wall, cpu = perf_counter(), process_time()
                    if store == "snapshot":
                        record["hit"] = reconcile_branch_change(
                            root, "refs/heads/" + previous, "refs/heads/" + current
                        )
                    else:
                        sweep = reconcile_workspace(root)
                        record["paths"] = sweep.indexed_files + sweep.removed_files
                    record[store] = [
                        round(1000 * (process_time() - cpu), 2),
                        round(1000 * (perf_counter() - wall), 2),
                    ]
                    if store == "snapshot":
                        record["bytes"] = sum(e.size_bytes for e in list_indexes() if e.snapshot)
                    actual = verify(root)
                    assert actual == expected[current], (
                        record,
                        store,
                        [k for k in actual if actual[k] != expected[current][k]],
                    )
            print(json.dumps(record), flush=True)
            previous = current


if __name__ == "__main__":
    replay(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
