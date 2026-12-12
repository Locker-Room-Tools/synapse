"""Replay linked checkout edits with forced builds, unconditional reuse and adaptive reuse."""

import argparse
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing, nullcontext
from pathlib import Path
from time import process_time
from unittest.mock import patch

from research.engine.worktree_seed import change_branch, git, verify
from synapse.core.indexing import index_workspace, worktrees
from synapse.core.watch import WatchWorker
from synapse.core.workspace import db_path


def benchmark(snapshot: Path, rounds: int, moves_only: bool) -> None:
    if rounds < 1 or any(p.is_symlink() for p in snapshot.rglob("*")):
        raise ValueError("Provide regular files and a positive round count")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        source = shutil.copytree(snapshot, base / "source", ignore=shutil.ignore_patterns(".git"))
        target = base / "target"
        git(source, "init", "-q", "--template=")
        git(source, "add", "-f", "-A")
        git(source, "commit", "-qm", "Initial")
        git(source, "worktree", "add", "-qb", "linked", str(target))
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "main")):
            stats = index_workspace(source, force=True)
            assert stats.indexed_files and not stats.failed_files
            donor = db_path(source)
            with closing(sqlite3.connect(donor)) as db:
                paths = [r[0] for r in db.execute("SELECT path FROM files ORDER BY path")]
            path = sorted(paths, key=lambda p: (source / p).stat().st_size)[len(paths) // 2]
            content = (source / path).read_bytes() + b"\n\n"
            (source / path).write_bytes(content)
            WatchWorker(source).apply_batch(reindex_paths=[path], remove_paths=[])
            assert "logical" in json.loads((donor.parent / "worktree-seed.json").read_text())
            (target / path).write_bytes(content)
            cases = ["move"] if moves_only else ["same", "local", "move"]
            if not moves_only and (target / "browser/ui/list/rangeMap.ts").exists():
                cases.insert(-1, "export")
            for case in cases:
                if case == "local":
                    (target / path).write_bytes(content + b"\n")
                if case == "export":
                    module = target / "browser/ui/list/rangeMap.ts"
                    original = module.read_bytes()
                    module.write_bytes(
                        original.replace(b"export function shift", b"function shift")
                    )
                if case == "move":
                    change_branch(source, target)
                expected = None
                for run in range(rounds):
                    order = ["reuse", "cold", "adaptive"]
                    if run % 2:
                        order.reverse()
                    for mode in order:
                        if case != "move" and mode == "cold" and run:
                            continue
                        with (
                            tempfile.TemporaryDirectory(dir=base) as data,
                            patch.dict(os.environ, SYNAPSE_DATA_DIR=data),
                            patch.object(worktrees, "_expensive_removals", return_value=False)
                            if mode == "reuse"
                            else nullcontext(),
                        ):
                            shutil.copytree(
                                donor.parent, Path(data) / "workspaces" / donor.parent.name
                            )
                            start = process_time()
                            result = index_workspace(target, force=mode == "cold")
                            cpu = process_time() - start
                            assert not result.failed_files
                            skipped = result.skipped_files
                            if mode == "cold":
                                assert skipped == 0
                            elif mode == "reuse" or case != "move":
                                changed = {"same": 0, "local": 1, "export": 1, "move": 2}[case]
                                assert skipped == len(paths) - changed
                            actual = verify(target)
                            if expected is None:
                                expected = actual
                            assert actual == expected
                            print(
                                json.dumps(
                                    dict(
                                        project=snapshot.name,
                                        case=case,
                                        mode=mode,
                                        cpu=cpu,
                                        skipped=skipped,
                                        files=len(paths),
                                        size=db_path(target).stat().st_size,
                                    )
                                ),
                                flush=True,
                            )
                if case == "export":
                    module.write_bytes(original)
                if case == "local":
                    (target / path).write_bytes(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path, nargs="+")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--moves-only", action="store_true")
    args = parser.parse_args()
    with patch.dict(os.environ, SYNAPSE_NO_IGNORE_BOOTSTRAP="1", SYNAPSE_WORKTREE_REUSE="1"):
        for root in args.snapshots:
            benchmark(root, args.rounds, args.moves_only)
