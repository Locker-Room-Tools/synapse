"""Single-process native event replay with a transaction-scoped, bounded AST cache."""

import argparse
import gc
import json
import os
import resource
import subprocess
import sys
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter_ns, process_time_ns
from typing import Any
from unittest.mock import patch

from tree_sitter import Language, Tree

from research.engine.multi45 import snapshot
from research.engine.parser47 import CALLER, MAX_BYTES, MAX_NODES, RecentTree
from synapse.core.indexing import hash_source, index_workspace, parse_source, parser, pipeline
from synapse.core.watch import reconcile
from synapse.core.watch.backend import EventWatchBackend
from synapse.core.watch.supervisor import run_watch_foreground
from synapse.core.watch.worker import WatchBatchResult, WatchWorker
from synapse.core.workspace import db_file_path

type Batch = dict[str, bytes | None]
type Pool = dict[Path, RecentTree]
TTL = 60


def stamp(root: Path) -> tuple[tuple[int, ...], ...]:
    db = db_file_path(root)
    result: list[tuple[int, ...]] = []
    for path in (db, db.with_name(db.name + "-wal")):
        try:
            state = path.stat()
        except FileNotFoundError:
            result.append(())
        else:
            result.append(
                (state.st_dev, state.st_ino, state.st_size, state.st_mtime_ns, state.st_ctime_ns)
            )
    return tuple(result)


def retain(pool: Pool, path: Path, tree: RecentTree) -> None:
    if tree.entry is None:
        return
    while pool:
        entries = [item.entry for item in [*pool.values(), tree] if item.entry]
        if (
            sum(len(item[3]) for item in entries) <= MAX_BYTES
            and sum(item[4].root_node.descendant_count for item in entries) <= MAX_NODES
        ):
            break
        del pool[next(iter(pool))]
    pool[path] = tree


@dataclass(slots=True)
class Reader:
    recent: RecentTree
    path: Path
    previous: str | None
    grammar: Language

    def parse(self, data: bytes) -> Tree:
        return self.recent.parse(self.path, self.grammar, data, self.previous, hash_source(data))


class Trial:
    """One foreground process, one root. Never patch a shared or parallel watcher."""

    def __init__(self, root: Path, slots: int, verify: bool = False) -> None:
        self.root = root
        self.slots = slots
        self.verify = verify
        self.pool: Pool = {}
        self.last = 0.0
        self.generation = stamp(root)
        self.hits = self.parses = 0

    def expire(self) -> None:
        if monotonic() - self.last >= TTL:
            self.pool.clear()

    def worker(self, root: Path) -> WatchWorker:
        assert root == self.root
        owner = self
        staged: Pool = {}

        class Worker(WatchWorker):
            def apply_batch(self, **kwargs: Any) -> WatchBatchResult:
                owner.expire()
                if not kwargs.get("remove_paths") and owner.generation == stamp(root):
                    staged.update(owner.pool)
                owner.pool.clear()
                try:
                    result = super().apply_batch(**kwargs)
                    if not result.failed_files and not result.removed_files:
                        owner.generation = stamp(root)
                        owner.last = monotonic()
                        owner.pool.update(staged)
                    return result
                finally:
                    staged.clear()

            def _reindex_file(self, rel_path: str, previous_hash: str | None, **kwargs: Any) -> Any:
                # The worker obtains previous_hash after BEGIN IMMEDIATE.
                def extract(
                    path: Path, language: str, source_bytes: bytes, workspace_root: Path
                ) -> parser.ParsedSource:
                    owner.parses += 1
                    recent = staged.pop(path, RecentTree())
                    if recent.entry and recent.entry[2] != previous_hash:
                        recent.entry = None
                    if len(staged) >= owner.slots:
                        del staged[next(iter(staged))]

                    factory = partial(Reader, recent, path, previous_hash)
                    with patch.object(parser, "Parser", factory):
                        value = parse_source(path, language, source_bytes, workspace_root)
                    if owner.verify:
                        assert value == parse_source(
                            path, language, source_bytes, workspace_root
                        ), path
                    owner.hits += int(recent.hit)
                    retain(staged, path, recent)
                    return value

                with patch.object(pipeline, "parse_source", extract):
                    return super()._reindex_file(rel_path, previous_hash, **kwargs)

        return Worker(root)


def history() -> Iterator[Batch]:
    """First-parent source changes, preserving each commit as one batch."""

    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", *args])

    revisions = (
        git("rev-list", "--first-parent", "-32", "3b55491", "--", "src/**/*.py")
        .decode()
        .splitlines()[::-1]
    )
    revisions.insert(0, revisions[0] + "^")
    last: dict[str, str] = {}
    for revision in revisions:
        files: dict[str, str] = {}
        for line in git("ls-tree", "-r", revision, "src").decode().splitlines():
            _, _, oid, path = line.split(maxsplit=3)
            if path.endswith(".py"):
                files[path] = oid
        batch: Batch = {path: None for path in last.keys() - files.keys()}
        for path, oid in files.items():
            if last.get(path) != oid:
                batch[path] = git("cat-file", "blob", oid)
        yield batch
        last = files


def vscode(source: Path) -> Iterator[Batch]:
    directory = Path(CALLER).parent
    initial: Batch = {
        str(f.relative_to(source)): f.read_bytes() for f in (source / directory).glob("*.ts")
    }
    yield initial
    names = [
        CALLER,
        str(directory / "copilotSessionSandbox.ts"),
        str(directory / "copilotSessionLauncher.ts"),
    ]
    for i, index in enumerate([0, 0, 0, 0, 1, 0, 1, 0, 2, 2, 1, 2, 0, 0, 0, 0]):
        name = names[index]
        data = initial[name]
        assert data and b"new Error" in data
        yield {name: data.replace(b"new Error", f"new Error{i}".encode(), 1)}


def write(root: Path, batch: Batch) -> None:
    for name, data in batch.items():
        path = root / name
        if data is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


def replay(root: Path, batches: Iterator[Batch], slots: int, verify: bool) -> None:
    write(root, next(batches))
    edits = list(batches)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from synapse.core.indexing import index_workspace; "
            "sys.exit(bool(index_workspace(sys.argv[1], force=True).failed_files))",
            str(root),
        ],
        check=True,
    )
    trial = Trial(root, slots, verify)
    original_wait = EventWatchBackend.wait
    index = 0
    started = cpu = 0
    woke = False

    def wait(backend: EventWatchBackend, stop: threading.Event, timeout: float) -> bool:
        nonlocal index, started, cpu, woke
        assert backend.name == "events"
        trial.expire()
        if started and woke:
            print(
                json.dumps(
                    dict(
                        batch=index,
                        files=len(edits[index - 1]),
                        slots=slots,
                        hits=trial.hits,
                        parses=trial.parses if slots else None,
                        wall=(perf_counter_ns() - started) / 1e6,
                        cpu=(process_time_ns() - cpu) / 1e6,
                    )
                ),
                flush=True,
            )
            started = 0
        if not started:
            if index == len(edits):
                stop.set()
                return True
            trial.hits = trial.parses = 0
            started, cpu = perf_counter_ns(), process_time_ns()
            write(root, edits[index])
            index += 1
        if perf_counter_ns() - started > 5e9:
            raise TimeoutError("Missing native event")
        woke = original_wait(backend, stop, timeout)
        return woke

    with (
        patch.object(EventWatchBackend, "wait", wait),
        patch.object(reconcile, "WatchWorker", trial.worker if slots else WatchWorker),
    ):
        run_watch_foreground(root, events=True, poll_interval_s=10)
    assert index == len(edits)
    gc.collect()
    rss = subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())])
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(
        json.dumps(
            dict(
                slots=slots,
                rss=int(rss) / 1024,
                peak=peak / (1024**2 if sys.platform == "darwin" else 1024),
            )
        )
    )
    if verify:
        worker = WatchWorker(root)
        graph = snapshot(worker, next(iter(edits[-1])))
        index_workspace(root, force=True)
        cold = snapshot(worker, next(iter(edits[-1])))
        print(json.dumps({key: value == cold[key] for key, value in graph.items()}))
        for key in ["files", "symbols", "relations", "imports"]:
            assert graph[key] == cold[key], key


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--vscode", type=Path)
    cli.add_argument("--slots", type=int, choices=[0, 1, 2], default=2)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    if args.verify and not args.slots:
        cli.error("--verify requires a reuse slot")
    with TemporaryDirectory() as temp:
        os.environ.update(SYNAPSE_DATA_DIR=temp + "/data", SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        replay(
            Path(temp).resolve() / "root",
            vscode(args.vscode) if args.vscode else history(),
            args.slots,
            args.verify,
        )
