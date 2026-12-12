"""Measure native wake hints with a periodic safety sweep in disposable workspaces.

Run with watchfiles available on the research interpreter's import path.
No runtime integration or dependency is required.
"""

import json
import os
import tempfile
import threading
import time
from pathlib import Path
from statistics import median
from unittest.mock import patch

from watchfiles import watch

from research.engine.worktree_seed import verify
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import OrientRequest, orient_workspace
from synapse.core.watch.reconcile import PollingSweep
from synapse.core.workspace import db_file_path


def run(root: Path) -> None:
    root.mkdir()
    target = root / "library.py"
    target.write_text("def oldname(): pass\n")
    for n in range(100):
        (root / f"user{n}.py").write_text("from library import oldname\ndef caller(): oldname()\n")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    sweep = PollingSweep(600)
    sweep.poll(root)
    start_cpu = time.process_time()
    for _ in range(3):
        time.sleep(5)
        sweep.poll(root)
    polling_cpu = time.process_time() - start_cpu
    stop, ready, dropped = threading.Event(), threading.Event(), threading.Event()
    discard = threading.Event()
    wakeups: list[str] = []
    failures: list[str] = []

    def supervise() -> None:
        due = time.monotonic() + 5
        try:
            for changes in watch(
                root,
                stop_event=stop,
                debounce=100,
                step=30,
                rust_timeout=100,
                yield_on_timeout=True,
                watch_filter=None,
                force_polling=False,
            ):
                ready.set()
                if changes and discard.is_set():
                    dropped.set()
                    changes.clear()
                if changes:
                    wakeups.append("event")
                    sweep.poll(root)
                elif time.monotonic() >= due:
                    wakeups.append("timer")
                    sweep.poll(root)
                else:
                    continue
                due = time.monotonic() + 5
        except Exception as exc:
            failures.append(str(exc))
            ready.set()

    def visible(name: str) -> bool:
        result = json.loads(
            orient_workspace(index, OrientRequest(terms=(name,)), workspace_root=root)
        )
        return any(m["n"] == name for m in result.get("matches", []))

    def wait_for(name: str, started: float) -> float:
        while not visible(name):
            if failures or time.monotonic() - started > 8:
                raise RuntimeError((name, failures))
            time.sleep(0.01)
        return round((time.monotonic() - started) * 1000, 1)

    worker = threading.Thread(target=supervise)
    worker.start()
    try:
        assert ready.wait(3) and not failures
        start_cpu = time.process_time()
        time.sleep(15.5)
        event_cpu = time.process_time() - start_cpu
        idle_sweeps = len(wakeups)
        timings = []
        previous = "oldname"
        for i in range(12):
            new = f"next_{i}"
            start = time.monotonic()
            target.write_text(f"def {new}(): pass\n")
            timings.append(wait_for(new, start))
            assert not visible(previous)
            previous = new
        start = time.monotonic()
        nested = root / "nested"
        nested.mkdir()
        for i in range(75):
            path = root / f"user{i}.py"
            if i < 25:
                path.unlink()
            elif i < 50:
                path.rename(nested / path.name)
            else:
                path.write_text(f"def edited{i}(): pass\n")
        (root / ".synapseignore").write_text("user99.py\n")
        (nested / "child.py").write_text("def nested_child(): pass\n")
        burst = wait_for("nested_child", start)
        time.sleep(0.4)
        assert not failures and wakeups.count("event")
        discard.set()
        start = time.monotonic()
        target.write_text("def after_drop(): pass\n")
        assert dropped.wait(2)
        assert not visible("after_drop")
        recovery = wait_for("after_drop", start)
        assert not visible(previous) and wakeups[-1] == "timer"
    finally:
        stop.set()
        worker.join(timeout=5)
    assert not worker.is_alive() and not failures
    actual = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(root.parent / "clean")):
        index_workspace(root, force=True)
        assert actual == verify(root)
    print(
        json.dumps(
            dict(
                polling_cpu_ms=round(polling_cpu * 1000, 1),
                event_cpu_ms=round(event_cpu * 1000, 1),
                idle_sweeps=idle_sweeps,
                edit_ms=timings,
                median_ms=median(timings),
                burst_ms=burst,
                dropped_recovery_ms=recovery,
                wakeups=wakeups,
                parity=True,
            )
        )
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory).resolve()
        os.environ.update(SYNAPSE_DATA_DIR=str(base / "data"), SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        run(base / "repo")
