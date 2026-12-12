"""Measure incremental donor maintenance and first use of linked worktrees."""

import argparse
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from statistics import median
from time import perf_counter, process_time
from unittest.mock import patch

from research.engine.worktree_seed import change_branch, git, verify
from synapse.core.indexing import index_workspace, seed_checksum, worktrees
from synapse.core.watch import WatchWorker
from synapse.core.watch import worker as watch_worker
from synapse.core.workspace import db_path


def _build(root: Path, force: bool) -> tuple[float, float, int]:
    wall, cpu = perf_counter(), process_time()
    stats = index_workspace(root, force=force)
    assert not stats.failed_files
    return perf_counter() - wall, process_time() - cpu, stats.skipped_files


def benchmark(snapshot: Path, rounds: int) -> None:
    if rounds < 1:
        raise ValueError("Provide at least one edit")
    if any(p.is_symlink() for p in snapshot.rglob("*")):
        raise ValueError("Use regular-file snapshots only")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        source = shutil.copytree(snapshot, base / "source", ignore=shutil.ignore_patterns(".git"))
        target = base / "linked"
        git(source, "init", "-q", "--template=")
        git(source, "add", "-f", "-A")
        git(source, "commit", "-qm", "Snapshot")
        git(source, "worktree", "add", "-qb", "branch", str(target))
        edit_times: list[list[float]] = [[], []]
        builds: list[tuple[float, float, int]] = []
        stores = [base / "baseline", base / "current"]
        checksum_cpu = 0.0
        checksum = seed_checksum.initial_checksum

        def measure(path: Path) -> str:
            nonlocal checksum_cpu
            started = process_time()
            result = checksum(path)
            checksum_cpu += process_time() - started
            return result

        stamp_cpu: list[float] = []
        stamp_files: list[int] = []

        def measure_stamp(
            root: Path, writer: sqlite3.Connection, paths: set[str], languages: list[str]
        ) -> dict[str, str] | None:
            start = process_time()
            result = worktrees.prepare_seed_stamp(root, writer, paths, languages)
            if result is not None:
                stamp_cpu.append(process_time() - start)
                stamp_files.append(len(paths))
            return result

        for i, store in enumerate(stores):
            with (
                patch.dict(os.environ, SYNAPSE_DATA_DIR=str(store), SYNAPSE_WORKTREE_REUSE=str(i)),
                patch.object(worktrees, "initial_checksum", measure),
            ):
                builds.append(_build(source, True))
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(stores[1])):
            donor = db_path(source)
            with closing(sqlite3.connect(donor)) as connection:
                paths = [r[0] for r in connection.execute("SELECT path FROM files ORDER BY path")]
        path = sorted(paths, key=lambda p: (source / p).stat().st_size)[len(paths) // 2]
        original = (source / path).read_bytes()
        for iteration in range(rounds):
            content = original + b"\n" * (1 + iteration % 2)
            (source / path).write_bytes(content)
            for i in (0, 1) if iteration % 2 else (1, 0):
                with (
                    patch.dict(
                        os.environ, SYNAPSE_DATA_DIR=str(stores[i]), SYNAPSE_WORKTREE_REUSE=str(i)
                    ),
                    patch.object(watch_worker, "prepare_seed_stamp", measure_stamp),
                ):
                    worker = WatchWorker(source)
                    start = process_time()
                    result = worker.apply_batch(reindex_paths=[path], remove_paths=[])
                    edit_times[i].append(process_time() - start)
                    assert result.indexed_files == 1
        (target / path).write_bytes(content)
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(stores[1])):
            assert len(stamp_cpu) == rounds
            expected = verify(source)
            sealed = json.loads((donor.parent / "worktree-seed.json").read_text())
            assert "logical" in sealed and "sha256" not in sealed
        paired: list[list[float]] = [[], []]
        for i in (0, 1, 1, 0):
            with (
                tempfile.TemporaryDirectory(dir=base) as data,
                patch.dict(os.environ, SYNAPSE_DATA_DIR=data),
            ):
                shutil.copytree(donor.parent, Path(data) / "workspaces" / donor.parent.name)
                _, cpu, skipped = _build(target, force=not i)
                assert skipped == i * len(paths), (skipped, len(paths))
                assert verify(target) == expected
                paired[i].append(cpu)
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(stores[1])):
            change_branch(source, target)
            with patch.object(worktrees, "_expensive_removals", return_value=False):
                _, edited_cpu, skipped = _build(target, force=False)
            assert skipped == len(paths) - 2
            edited = verify(target)
            _, forced_cpu, skipped = _build(target, force=True)
            assert skipped == 0 and verify(target) == edited
        print(
            json.dumps(
                dict(
                    project=snapshot.name,
                    files=len(paths),
                    edit=path,
                    checksum_cpu=checksum_cpu,
                    stamp_cpu=stamp_cpu,
                    stamp_files=stamp_files,
                    edited_cpu=[forced_cpu, edited_cpu],
                    build_cpu=[b[1] for b in builds],
                    watch_cpu=[median(x) for x in edit_times],
                    clone_cpu=[median(x) for x in paired],
                    edits=edit_times,
                    trials=paired,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path, nargs="+")
    parser.add_argument("--rounds", type=int, default=10)
    args = parser.parse_args()
    with patch.dict(os.environ, SYNAPSE_NO_IGNORE_BOOTSTRAP="1", SYNAPSE_WORKTREE_REUSE="1"):
        for snapshot in args.snapshots:
            benchmark(snapshot, args.rounds)
