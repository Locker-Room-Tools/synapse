"""Measure concurrent navigation in temporary workspaces with stopped watchers."""

import json
import os
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from time import perf_counter, process_time
from unittest.mock import patch

from synapse.core.indexing import index_workspace
from synapse.core.watch import read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.mcp.tools import synapse_orient


def populate(root: Path, name: str, callers: int) -> None:
    (root / "lib.py").write_text(f"def {name}(): return 42\n")
    for number in range(callers):
        (root / f"call{number}.py").write_text(
            f"from lib import {name}\ndef test{number}(): return {name}()\n"
        )


def measure(base: Path, clients: int, *, shared: bool, edited: bool = True) -> None:
    roots = [base / f"ws{i}" for i in range(1 if shared else clients)]
    for root in roots:
        root.mkdir()
        populate(root, "oldfunc" if edited else "newfunc", 0 if shared else 12)
        index_workspace(root)
        if edited:
            populate(root, "newfunc", 0 if shared else 12)

    gate = threading.Barrier(clients, timeout=30)

    def request(root: Path) -> float:
        gate.wait()
        start = perf_counter()
        response = synapse_orient(["newfunc", "oldfunc"], workspace_path=str(root))
        elapsed = (perf_counter() - start) * 1000
        assert [match["n"] for match in json.loads(response)["matches"]] == ["newfunc"]
        return elapsed

    try:
        with (
            ThreadPoolExecutor(clients) as pool,
            patch.object(subprocess, "Popen", wraps=subprocess.Popen) as spawn,
        ):
            start = process_time()
            samples = list(pool.map(request, roots * clients if shared else roots))
            cpu = (process_time() - start) * 1000
        statuses = [read_watch_status(root) for root in roots]
        assert all(s.running and not s.needs_reconcile for s in statuses)
        print(
            f"{clients=} workspaces={len(roots)} {edited=} launches={spawn.call_count} "
            f"median_ms={median(samples):.1f} max_ms={max(samples):.1f} parent_cpu_ms={cpu:.1f}",
            flush=True,
        )
    finally:
        for root in roots:
            status = read_watch_status(root)
            if status.running:
                request_watch_stop(root, expected_pid=status.pid)
        for root in roots:
            assert wait_for_watch_to_stop(root, timeout_s=15)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled.")
    for clients, shared, edited in (
        (1, True, True),
        (8, True, True),
        (16, True, True),
        (23, False, False),
        (23, False, True),
    ):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, SYNAPSE_DATA_DIR=str(Path(tmp) / "store")),
        ):
            measure(Path(tmp).resolve(), clients, shared=shared, edited=edited)
