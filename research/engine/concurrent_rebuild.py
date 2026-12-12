"""Probe forced publication with two readers and a live local watch daemon."""

import os
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event

from research.engine.defer_indexes import DEFERRED_NAMES
from synapse.core import lifecycle
from synapse.core.watch.daemon import wait_for_watch_to_stop
from synapse.core.watch.state import read_watch_status
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import DATA_ROOT_ENV_VAR, db_path


def sample(database: Path, stop: Event) -> int:
    completed = 0
    while not stop.is_set():
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as reader:
            reader.execute("BEGIN")
            names = {
                name
                for (name,) in reader.execute("SELECT name FROM sqlite_master WHERE type='index'")
            }
            if DEFERRED_NAMES - names:
                raise RuntimeError("Published an incomplete index catalog")
            count = reader.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
            if count != 120:
                raise RuntimeError(f"Unexpected symbol count {count}")
        completed += 1
        stop.wait(0.005)
    return completed


def check(root: Path) -> None:
    root.mkdir()
    (root / "sample.py").write_text(
        "".join(f"def item{i}(): return 42\n" for i in range(120)), encoding="utf-8"
    )
    stop = Event()
    try:
        lifecycle._prepare_workspace(root, navigation=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            readers = [pool.submit(sample, db_path(root), stop) for _ in range(2)]
            try:
                for _ in range(3):
                    before = read_watch_status(root)
                    lifecycle._prepare_workspace(root, navigation=True, force=True)
                    after = read_watch_status(root)
                    if not before.running or not after.running or before.pid == after.pid:
                        raise RuntimeError("Expected watch daemon restart")
            finally:
                stop.set()
            counts = [future.result() for future in readers]
            if min(counts) == 0:
                raise RuntimeError("A reader did not obtain a snapshot")
            print("Successful read transactions per thread", counts)
    finally:
        owner = read_watch_status(root)
        if owner.running and owner.pid is not None:
            request_watch_stop(root, expected_pid=owner.pid)
            if not wait_for_watch_to_stop(root):
                raise RuntimeError("Temporary watch daemon failed to stop")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="synapse-concurrency-") as directory:
        scratch = Path(directory).resolve()
        os.environ[DATA_ROOT_ENV_VAR] = str(scratch / "data")
        os.environ["SYNAPSE_NO_IGNORE_BOOTSTRAP"] = "1"
        check(scratch / "workspace")
