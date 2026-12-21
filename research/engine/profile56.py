"""Profile warm MCP handlers on recorded benchmark requests and separate common names."""

import argparse
import cProfile
import hashlib
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from functools import partial
from pathlib import Path
from statistics import median
from time import perf_counter_ns, process_time_ns
from typing import Any
from unittest.mock import patch

from research.benchmarks.trial import invoke
from research.engine.sql_replay import CASE_QUERIES, timings
from synapse.core.workspace import db_file_path

type Call = tuple[Path, str, dict[str, Any]]


def profile(calls: list[Call]) -> dict[str, object]:
    def replay() -> list[str]:
        return [invoke(*call) for call in calls]

    expected = replay()
    for (_, tool, args), raw in zip(calls, expected, strict=True):
        data = json.loads(raw)
        assert not any(key == "missing" or key.endswith("_rejected") for key in data)
        if tool == "orient":
            assert data["matches"]
        elif args.get("mode") == "path":
            assert data["status"] == "found"
        elif "line" in args:
            assert data["window"]
        else:
            assert data.get("symbols") or data.get("continuations")

    samples: dict[str, list[int]] = defaultdict(list)
    totals = []
    passes = 7
    for _ in range(passes):
        total = 0
        for call, raw in zip(calls, expected, strict=True):
            _, tool, args = call
            group = "line" if "line" in args else args.get("mode", tool)
            start = perf_counter_ns()
            reply = invoke(*call)
            elapsed = perf_counter_ns() - start
            assert reply == raw
            samples[group].append(elapsed)
            total += elapsed
        totals.append(total / 1e6)

    sql: Counter[str] = Counter()
    connect = sqlite3.connect

    def trace(statement: str) -> None:
        origin = sys._getframe(1).f_code.co_name
        query = statement.lstrip()
        verb = "COUNT" if query.startswith("SELECT COUNT(") else query.split()[0]
        sql[f"{origin} {verb}"] += 1

    def traced(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        connection: sqlite3.Connection = connect(*args, **kwargs)
        connection.set_trace_callback(trace)
        return connection

    with patch("sqlite3.connect", traced):
        traced_replies = replay()
    assert traced_replies == expected and sql

    profiler = cProfile.Profile()
    profiled = profiler.runcall(replay)
    assert profiled == expected
    inclusive = {}
    sqlite_ms = 0.0
    for entry in profiler.getstats():
        code = entry.code
        if isinstance(code, str):
            if "sqlite3." in code:
                sqlite_ms += entry.inlinetime * 1000
        elif "/synapse/" in code.co_filename:
            inclusive[code.co_qualname] = round(entry.totaltime * 1000, 3)
    return {
        "median_pass_ms": median(totals),
        "requests": {
            k: timings(v) | {"mean_pass_ms": sum(v) / passes / 1e6} for k, v in samples.items()
        },
        "sql": sql,
        "sqlite_self_ms": round(sqlite_ms, 3),
        "serialize_inclusive_ms": inclusive["serialize"],
        "profile_inclusive_ms": dict(Counter(inclusive).most_common(25)),
        "unresolved_ms": inclusive.get("ReadProjections.unresolved_references_by_name", 0),
    }


def compare_counts(calls: list[Call]) -> dict[str, object]:
    expected = [invoke(*call) for call in calls]
    hits = 0

    # shortcut: fixed read-only SQL only, pass totals explicitly for production use.
    class ReuseCount(sqlite3.Connection):
        last: tuple[str, tuple[object, ...]] | None = None
        total: int

        def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
            nonlocal hits
            normalized = " ".join(sql.split())
            if not normalized.startswith("SELECT COUNT(*) FROM symbols ") or "LIKE" not in sql:
                return super().execute(sql, parameters)
            key = (normalized, tuple(parameters))
            if self.last == key:
                hits += 1
            else:
                self.total = super().execute(sql, parameters).fetchone()[0]
                self.last = key
            # Preserve the cursor interface even on a hit in this read-only experiment.
            return super().execute("SELECT ?", (self.total,))

    reuse = partial(sqlite3.connect, factory=ReuseCount)
    results: dict[str, list[dict[str, float]]] = defaultdict(list)
    for arm in "ABBA" * 2:
        with patch("sqlite3.connect", reuse if arm == "B" else sqlite3.connect):
            results[arm].append(measured_pass(calls, expected))
        if arm == "B" and not hits:
            return {"hits_per_pass": 0}
    assert hits == 195 * len(results["B"])
    return {"wall_cpu_ms": results, "hits_per_pass": hits // len(results["B"])}


def measured_pass(calls: list[Call], expected: list[str]) -> dict[str, float]:
    """Time one warm pass, keeping byte equivalence checks outside the timer."""
    outputs = []
    orient_ns = 0
    start, cpu = perf_counter_ns(), process_time_ns()
    for call in calls:
        before = perf_counter_ns()
        outputs.append(invoke(*call))
        if call[1] == "orient":
            orient_ns += perf_counter_ns() - before
    wall_ms = (perf_counter_ns() - start) / 1e6
    cpu_ms = (process_time_ns() - cpu) / 1e6
    assert outputs == expected
    return dict(wall=wall_ms, cpu=cpu_ms, orient_wall=orient_ns / 1e6)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("py", type=Path)
    parser.add_argument("ts", type=Path)
    parser.add_argument(
        "--once", action="store_true", help="Measure one warm pass for cross-version comparisons"
    )
    args = parser.parse_args()
    roots = {"py": args.py.resolve(), "ts": args.ts.resolve()}
    recorded: list[Call] = []
    sessions = Path(__file__).with_suffix(".jsonl").read_text().splitlines()
    assert len(sessions) == 40
    for line in sessions:
        lang, *steps = json.loads(line)
        assert "terms" in steps[0]
        for step in steps:
            recorded.append((roots[lang], "orient" if "terms" in step else "inspect", step))
    assert len(recorded) == 162
    if args.once:
        expected = [invoke(*call) for call in recorded]
        digest = hashlib.sha256(json.dumps(expected).encode()).hexdigest()
        print(json.dumps(dict(digest=digest, **measured_pass(recorded, expected))))
        return
    with closing(sqlite3.connect(db_file_path(roots["ts"]).as_uri() + "?mode=ro", uri=True)) as db:
        common: list[Call] = [
            (roots["ts"], "inspect", {"symbols": [h]})
            for (h,) in db.execute(CASE_QUERIES["common"])
        ]
    assert len(common) == 10
    print(
        json.dumps(
            {
                "recorded": profile(recorded),
                "common": profile(common),
                "counts": compare_counts(recorded),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
