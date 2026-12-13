"""Measure a real shared host under ignored writes and concurrent source generation."""

import argparse
import json
import os
import statistics
import tempfile
import time
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from research.engine.worktree_seed import verify
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.watch import ensure_watch_daemon, read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_file_path


def run(base: Path, seconds: int, writers: int = 3, mixed_only: bool = False) -> None:
    roots = [base / f"repo{i}" for i in range(writers + 1)]
    noisy = roots[:-1]
    for root in roots:
        root.mkdir()
        (root / ".synapseignore").write_text("output/\n")
        (root / "output").mkdir()
        for i in range(600 if root in noisy else 2):
            (root / f"m{i}.py").write_text(f"def f{i}(): return 0\n")
        index_workspace(root)
    indexes = [SymbolIndex(db_file_path(r), read_only=True) for r in roots]
    try:
        hosts = [ensure_watch_daemon(r) for r in roots]
        assert len({h.pid for h in hosts}) == 1 and all(h.backend == "shared-events" for h in hosts)
        proc = import_module("psutil").Process(hosts[0].pid)
        for live in (True,) if mixed_only else (False, True):
            sample_due = 0.0
            marks = [read_watch_status(r).last_full_sweep_ts for r in noisy]
            sweeps = 0
            elapsed: list[float] = []
            c = sum(proc.cpu_times()[:2])
            start = time.monotonic()
            n = 0
            due = start + 0.5
            pending = ""
            sent = 0.0
            while time.monotonic() - start < seconds or pending:
                now = time.monotonic()
                if mixed_only and now >= sample_due:
                    print(
                        json.dumps(
                            dict(
                                seconds=round(now - start, 2),
                                pid=proc.pid,
                                rss_mib=round(proc.memory_info().rss / 2**20, 2),
                                threads=proc.num_threads(),
                                fds=proc.num_fds(),
                                markers=len(elapsed),
                                sweeps=sweeps,
                            )
                        ),
                        flush=True,
                    )
                    sample_due = now + 5
                if pending:
                    if indexes[-1].search_symbols(pending):
                        elapsed.append(round((time.monotonic() - sent) * 1000, 1))
                        pending = ""
                    elif now - sent > 10:
                        raise TimeoutError("small root starved")
                elif now >= due and now - start < seconds:
                    pending = f"visible{int(live)}_{n}"
                    sent = now
                    (roots[-1] / "marker.py").write_text(f"def {pending}(): pass\n")
                    due = now + 1
                for j, root in enumerate(noisy):
                    (root / "output" / f"chunk{n % 40}.py").write_text(f"def ignored{n}(): pass\n")
                    if live and n % 10 == 0:
                        temp = root / "fresh.tmp"
                        temp.write_text(f"def f0(): return {n}\n")
                        temp.replace(root / "m0.py")
                    state = read_watch_status(root)
                    assert (
                        state.pid == proc.pid
                        and state.running
                        and not state.degraded
                        and state.backend == "shared-events"
                    )
                    if state.last_full_sweep_ts != marks[j]:
                        sweeps += 1
                        marks[j] = state.last_full_sweep_ts
                n += 1
                time.sleep(0.02)
            cpu = (sum(proc.cpu_times()[:2]) - c) / (time.monotonic() - start) * 100
            print(
                json.dumps(
                    dict(
                        live=live,
                        writes=n * writers,
                        edits=((n + 9) // 10) * writers if live else 0,
                        observed_sweeps=sweeps,
                        cpu=round(cpu, 2),
                        rss_mib=round(proc.memory_info().rss / 2**20, 2),
                        small_count=len(elapsed),
                        small_p50=statistics.median(elapsed),
                        small_worst=max(elapsed),
                        small_p95=sorted(elapsed)[(95 * len(elapsed) - 1) // 100],
                        small_p99=sorted(elapsed)[(99 * len(elapsed) - 1) // 100],
                        slow=sum(t > 300 for t in elapsed),
                    )
                ),
                flush=True,
            )
        for root, index in zip(roots, indexes, strict=True):
            target = root / "final.py"
            target.write_text("def final_marker(): pass\n")
            deadline = time.monotonic() + 10
            while not index.search_symbols("final_marker"):
                assert time.monotonic() < deadline
                time.sleep(0.02)
        if mixed_only:
            time.sleep(5)
            print(
                json.dumps(
                    dict(
                        settled_rss_mib=round(proc.memory_info().rss / 2**20, 2),
                        threads=proc.num_threads(),
                        fds=proc.num_fds(),
                    )
                ),
                flush=True,
            )
    finally:
        for root in roots:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)
    for root in roots:
        before = verify(root)
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "clean")):
            index_workspace(root, force=True)
            assert before == verify(root)
    print(f"All {len(roots)} clean builds match")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--writers", type=int, default=3)
    parser.add_argument("--mixed-only", action="store_true")
    args = parser.parse_args()
    if args.writers < 1 or args.seconds < 1:
        parser.error("writers and seconds must be positive")
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        os.environ.update(
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_WATCH_EVENTS="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        )
        run(base, args.seconds, args.writers, args.mixed_only)
