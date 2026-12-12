"""Measure unresolved-name lookup incidence and marginal cost on read-only snapshots."""

import argparse
import json
import random
import sqlite3
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from research.context.trajectories import follow
from research.engine.sql_replay import (
    CASE_QUERIES,
    CREATE_INDEX,
    INDEX_NAME,
    Case,
    SnapshotIndex,
    run_pass,
    timings,
    used_bytes,
    verify_parity,
    wire_bytes,
)
from research.inspect_replay import mixed_targets
from synapse.core.index import ReadProjections, SymbolIndex
from synapse.core.models import Relation
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_path


def workload(root: Path, database: Path, mixed: bool) -> dict[str, list[Case]]:
    with closing(sqlite3.connect(database)) as db:
        handles = [h for (h,) in db.execute(CASE_QUERIES["random"])]
        common = [h for (h,) in db.execute(CASE_QUERIES["common"])]
    sample = random.Random(42).sample(handles, 240)
    groups = {"common": common, "sample": sample}
    if mixed:
        targets = [h for h, _ in mixed_targets(database)]
        index = SnapshotIndex(database)
        neighbors = []
        for handle in targets:
            response = json.loads(
                inspect_symbols(index, InspectRequest((handle,)), workspace_root=root)
            )
            choice = follow(response)
            if choice is None:
                raise ValueError(f"No visible neighbor for {handle}")
            group, position = choice
            neighbors.append(response["symbols"][0][group][position][0])
        groups.update(target=targets, follow=neighbors)
    result = {k: [Case(k, InspectRequest((h,))) for h in values] for k, values in groups.items()}
    result["triples"] = [
        Case("triples", InspectRequest(tuple(sample[i : i + 3]))) for i in range(0, len(sample), 3)
    ]
    return result


def incidence(index: SymbolIndex, root: Path, cases: list[Case]) -> dict[str, int]:
    original = ReadProjections.unresolved_references_by_name
    counts: Counter[str] = Counter()

    def lookup(
        reads: ReadProjections, name: str, *, limit: int | None = None
    ) -> tuple[list[Relation], int]:
        start = perf_counter_ns()
        rows, total = original(reads, name, limit=limit)
        counts["lookup_ns"] += perf_counter_ns() - start
        counts["lookups"] += 1
        counts["empty"] += int(total == 0)
        counts["counts"] += int(limit is not None and len(rows) == limit)
        counts["hundred_plus"] += int(total >= 100)
        return rows, total

    with patch.object(ReadProjections, "unresolved_references_by_name", lookup):
        counts["inspect_ns"] = run_pass(index, root, cases).total_ns
    return dict(counts)


def compare(root: Path, scratch: Path, mixed: bool, source: Path) -> dict[str, object]:
    paths = {arm: scratch / arm for arm in "AB"}
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
        for path in paths.values():
            with closing(sqlite3.connect(path)) as dst:
                src.backup(dst)
                dst.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")
    with closing(sqlite3.connect(paths["B"])) as db:
        start = perf_counter_ns()
        db.execute(CREATE_INDEX)
        created_ms = (perf_counter_ns() - start) / 1e6
    indexes = {arm: SnapshotIndex(path) for arm, path in paths.items()}
    report: dict[str, object] = {
        "create_ms": created_ms,
        "sizes": {arm: p.stat().st_size for arm, p in paths.items()},
        "used_bytes": {arm: used_bytes(p) for arm, p in paths.items()},
    }
    for group, cases in workload(root, paths["A"], mixed).items():
        baseline = wire_bytes(run_pass(indexes["A"], root, cases))
        verify_parity(baseline, run_pass(indexes["B"], root, cases), cases, "B")
        totals: dict[str, list[float]] = {"A": [], "B": []}
        profiles: dict[str, list[dict[str, int]]] = {"A": [], "B": []}
        for arm in "ABBA" * 2:
            replay = run_pass(indexes[arm], root, cases)
            verify_parity(baseline, replay, cases, arm)
            totals[arm].append(replay.total_ns / 1e6)
        for arm in "ABBA" * 2:
            profiles[arm].append(incidence(indexes[arm], root, cases))
        report[group] = {
            "requests": len(cases),
            "incidence": {k: v for k, v in profiles["A"][0].items() if not k.endswith("_ns")},
            "wall_ms": totals,
            "lookup_ms": {
                arm: median(p["lookup_ns"] for p in runs) / 1e6 for arm, runs in profiles.items()
            },
            "share_pct": {
                arm: median(100 * p["lookup_ns"] / p["inspect_ns"] for p in runs)
                for arm, runs in profiles.items()
            },
        }
    return report


def measure_prepared(root: Path, database: Path) -> None:
    """Compare engines on identical seeded requests against disposable prebuilt arms."""
    index = SnapshotIndex(database)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        handles = random.Random(42).sample([h for (h,) in db.execute(CASE_QUERIES["random"])], 240)
        has_index = bool(
            db.execute("SELECT 1 FROM sqlite_schema WHERE name=?", (INDEX_NAME,)).fetchone()
        )
    for batch in (1, 3):
        cases = [
            Case("sample", InspectRequest(tuple(handles[i : i + batch])))
            for i in range(0, len(handles), batch)
        ]
        run = run_pass(index, root, cases)
        print(
            json.dumps(
                {
                    "index": has_index,
                    "batch": batch,
                    "total_ms": run.total_ns / 1e6,
                    "sha256": sha256(b"\n".join(wire_bytes(run))).hexdigest(),
                    **timings(run.request_ns),
                }
            ),
            flush=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument(
        "--mixed", action="store_true", help="Include Synapse production/test anchors"
    )
    parser.add_argument("--snapshot", type=Path, help="Prebuilt index matching the frozen sources")
    parser.add_argument(
        "--prepared",
        action="store_true",
        help="Run just the seeded queries on an existing scratch snapshot",
    )
    args = parser.parse_args()
    if args.prepared and (args.mixed or not args.snapshot):
        parser.error("--prepared requires --snapshot and excludes --mixed")
    root = args.workspace.resolve(strict=True)
    source = args.snapshot.resolve(strict=True) if args.snapshot else db_path(root)
    if args.prepared:
        measure_prepared(root, source)
        return
    with TemporaryDirectory() as temp:
        print(json.dumps(compare(root, Path(temp), args.mixed, source)))


if __name__ == "__main__":
    main()
