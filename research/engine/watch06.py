"""Compare automatic watcher backends on the same timed edits in disposable stores."""

import json
import os
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from research.engine.worktree_seed import verify
from synapse.core.indexing import index_workspace
from synapse.core.watch import ensure_watch_daemon, read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.mcp.tools import synapse_inspect, synapse_orient


def replace(root: Path, file: str, name: str, value: int) -> float:
    start = monotonic()
    tmp = root / "new.tmp"
    tmp.write_text(f"def {name}(): return {value}\n", encoding="utf-8")
    tmp.replace(root / file)
    return (monotonic() - start) * 1000


def visible(root: Path, name: str, value: int) -> bool:
    page = json.loads(synapse_orient(terms=[name], workspace_path=str(root)))
    for row in page.get("matches", []):
        match = dict(zip(page["match_fields"], row, strict=False)) if isinstance(row, list) else row
        if match["n"] == name:
            handle = match["h"]
            response = json.loads(synapse_inspect(symbols=[handle], workspace_path=str(root)))
            text = response["symbols"][0]["src"]["text"]
            assert text.strip() == f"def {name}(): return {value}"
            return True
    return False


def measure(base: Path, events: bool, rounds: int = 3) -> None:
    roots = [base / "small", base / "busy"]
    for root, size in zip(roots, (2, 600), strict=True):
        root.mkdir()
        for i in range(size):
            replace(root, f"m{i}.py", f"f{i}", i)
        assert not index_workspace(root).failed_files
    backend = "shared-events" if events else "shared-polling"
    try:
        hosts = [ensure_watch_daemon(root) for root in roots]
        assert len({h.pid for h in hosts}) == 1 and all(h.backend == backend for h in hosts)
        proc = import_module("psutil").Process(hosts[0].pid)
        for phase in ("idle", "quiet", "mixed"):
            start_cpu = sum(proc.cpu_times()[:2])
            start = monotonic()
            writes: list[float] = []
            markers: list[float] = []
            delays: list[float] = []
            if phase == "idle":
                sleep(6)
            else:
                for i in range(rounds):
                    tick = start + i * 5.6
                    name = f"probe_{phase}_{i}"
                    markers.append(replace(roots[0], "marker.py", name, i))
                    sent = monotonic()
                    found = False
                    for j in range(112):
                        if phase == "mixed" and j % 5 == 0:
                            writes.append(replace(roots[1], "m0.py", "f0", 1 + 112 * i + j))
                        if not found and visible(roots[0], name, i):
                            delays.append((monotonic() - sent) * 1000)
                            found = True
                        sleep(max(0, tick + (j + 1) * 0.05 - monotonic()))
            elapsed = monotonic() - start
            cpu = (sum(proc.cpu_times()[:2]) - start_cpu) * 100 / elapsed
            for root in roots:
                status = read_watch_status(root)
                assert status.running and status.pid == proc.pid and status.backend == backend
                assert not status.degraded and not status.errors_count
            print(
                json.dumps(
                    dict(
                        backend=backend,
                        phase=phase,
                        seconds=elapsed,
                        cpu=cpu,
                        marker_ms=markers,
                        writer_ms=writes,
                        visible_ms=delays,
                        missed=len(markers) - len(delays),
                    )
                ),
                flush=True,
            )
        for root in roots:
            replace(root, "final.py", "final_marker", 1)
            deadline = monotonic() + 12
            while not visible(root, "final_marker", 1):
                assert monotonic() < deadline
                sleep(0.05)
    finally:
        for root in roots:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)
    for root in roots:
        before = verify(root)
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "clean")):
            assert not index_workspace(root, force=True).failed_files
            assert verify(root) == before
    print(json.dumps(dict(backend=backend, verified=len(roots))), flush=True)


def run(events: bool, rounds: int = 3) -> None:
    with TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        with patch.dict(
            os.environ,
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_WATCH_EVENTS=str(int(events)),
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_DATA_DIR=str(base / "store"),
        ):
            measure(base, events, rounds)


if __name__ == "__main__":
    for use_events in (False, True, True, False):
        run(use_events)
