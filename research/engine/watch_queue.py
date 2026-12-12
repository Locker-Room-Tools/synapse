"""Measure wake latency during four concurrent edit batches in a disposable store."""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.watch import ensure_watch_daemon, read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_file_path


def populate(root: Path, generation: int, count: int) -> None:
    for i in range(count):
        prefix = f"work_{generation}_{i}"
        body = [f"def {prefix}(): return {generation}"]
        body.extend(f"def caller_{i}_{j}(): return {prefix}()" for j in range(20))
        (root / f"part{i}.py").write_text("\n".join(body) + "\n", encoding="utf-8")


def start(root: Path) -> int | None:
    return ensure_watch_daemon(root, poll_interval_s=2).pid


def stop(root: Path) -> None:
    request_watch_stop(root)
    if not wait_for_watch_to_stop(root, timeout_s=30):
        raise TimeoutError(root)


def trial(large: list[Path], small: Path, generation: int, files: int) -> None:
    for root in large:
        populate(root, generation, files)
    populate(small, generation, 1)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        statuses = [read_watch_status(root) for root in large]
        if all(
            (s.last_reconcile_started_at or "") > (s.last_reconcile_finished_at or "")
            for s in statuses
        ):
            break
        time.sleep(0.01)
    else:
        raise TimeoutError("No overlapping sweeps")
    began = time.monotonic()
    pid = start(small)
    assert pid == statuses[0].pid
    wake = time.monotonic() - began
    assert SymbolIndex(db_file_path(small)).search_symbols(f"work_{generation}_0")
    stop(small)
    for root, initial in zip(large, statuses, strict=True):
        while (
            read_watch_status(root).last_reconcile_finished_at == initial.last_reconcile_finished_at
        ):
            if time.monotonic() > deadline:
                raise TimeoutError(root)
            time.sleep(0.01)
    elapsed = time.monotonic() - began
    for root in large:
        index = SymbolIndex(db_file_path(root))
        assert len(index.search_symbols(f"work_{generation}_", limit=files + 1)) == files
        assert not index.search_symbols(f"work_{generation - 1}_")
    print(json.dumps(dict(generation=generation, wake_s=wake, all_s=elapsed)), flush=True)


def run(base: Path, repeats: int, files: int) -> None:
    os.environ.update(
        SYNAPSE_SHARED_WATCH="1", SYNAPSE_DATA_DIR=str(base / "data"), SYNAPSE_WATCH_IDLE_HOURS="24"
    )
    large = [base / str(i) for i in range(4)]
    small = base / "small"
    for root in [*large, small]:
        root.mkdir()
        populate(root, 0, 1 if root == small else files)
        index_workspace(root)
    with ThreadPoolExecutor(4) as pool:
        for generation in range(1, repeats + 1):
            # Restart together so successive poll intervals do not drift apart.
            try:
                pids = set(pool.map(start, large))
                assert len(pids) == 1 and None not in pids
                assert read_watch_status(large[0]).shared_session
                trial(large, small, generation, files)
            finally:
                list(pool.map(stop, [small, *large]))


if __name__ == "__main__":
    if sys.platform not in {"darwin", "linux"}:
        raise SystemExit("Shared watch requires macOS or Linux")
    with TemporaryDirectory() as directory:
        run(Path(directory).resolve(), 6, 160)
