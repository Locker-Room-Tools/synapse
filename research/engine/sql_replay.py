"""Replay warm inspection with and without the unresolved-name index on disposable backups."""

import argparse
import json
import random
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_file_path

INDEX_NAME = "idx_unresolved_references"
CREATE_INDEX = f"""
    CREATE INDEX {INDEX_NAME}
    ON relations(to_name, kind, to_symbol_id, from_file_path, id)
    WHERE kind = 'references' AND to_symbol_id IS NULL
"""
PASSES = "ABBA" * 2
CASE_QUERIES = {
    "fan": """
        SELECT handle
        FROM symbols s
        JOIN (
            SELECT to_symbol_id, count(*) n FROM relations
            WHERE to_symbol_id IS NOT NULL GROUP BY to_symbol_id
        ) r ON s.id = r.to_symbol_id
        ORDER BY n DESC, s.id LIMIT 10
    """,
    "common": """
        WITH names AS (
            SELECT to_name, count(*) n FROM relations
            WHERE to_symbol_id IS NULL AND kind = 'references'
              AND to_name IN (
                  SELECT name FROM symbols WHERE kind IN ('method', 'function', 'class')
              )
            GROUP BY to_name ORDER BY n DESC, to_name LIMIT 10
        )
        SELECT handle FROM symbols s JOIN names n ON s.name = n.to_name
        WHERE s.id = (
            SELECT min(id) FROM symbols
            WHERE name = n.to_name AND kind IN ('method', 'function', 'class')
        )
        ORDER BY n.n DESC, s.id
    """,
    "large": """
        SELECT handle FROM symbols s
        JOIN (SELECT file_path, count(*) n FROM symbols GROUP BY file_path) f
            ON s.file_path = f.file_path
        WHERE s.id = (
            SELECT min(id) FROM symbols
            WHERE file_path = f.file_path AND kind IN ('method', 'function', 'class')
        )
        ORDER BY n DESC, s.id LIMIT 10
    """,
    "random": """
        SELECT handle FROM symbols WHERE kind IN ('method', 'function', 'class') ORDER BY id
    """,
}
UNRESOLVED_FILTER = "FROM relations WHERE kind = ? AND to_name = ? AND to_symbol_id IS NULL"
PLAN_QUERIES: dict[str, tuple[str, tuple[str | int, ...]]] = {
    "page": (
        f"SELECT * {UNRESOLVED_FILTER} ORDER BY from_file_path, id LIMIT ?",
        ("references", "test", 5),
    ),
    "count": (f"SELECT COUNT(*) {UNRESOLVED_FILTER}", ("references", "test")),
}


@dataclass(slots=True)
class Case:
    group: str
    request: InspectRequest


@dataclass(slots=True)
class ReplayPass:
    responses: list[str]
    request_ns: list[int]
    total_ns: int


class SnapshotIndex(SymbolIndex):
    """Use a prepared scratch schema verbatim. Initialization would recreate the control index."""

    def __init__(self, path: Path) -> None:
        self.db_path = path


class CountingIndex(SnapshotIndex):
    def __init__(self, path: Path) -> None:
        self.statements = 0
        super().__init__(path)

    def _connect(self) -> sqlite3.Connection:
        connection = super()._connect()
        connection.set_trace_callback(self._count_statement)
        return connection

    def _count_statement(self, statement: str) -> None:
        self.statements += 1


def select_cases(connection: sqlite3.Connection) -> list[Case]:
    cases: list[Case] = []
    for group, query in CASE_QUERIES.items():
        handles: list[str] = [handle for (handle,) in connection.execute(query)]
        size = 1
        if group == "random":
            handles = random.Random(42).sample(handles, 120)
            size = 3
        cases.extend(
            Case(group, InspectRequest(symbols=tuple(handles[start : start + size])))
            for start in range(0, len(handles), size)
        )
    return cases


def used_bytes(database: Path) -> int:
    """Exclude free pages retained when removing an index from a scratch copy."""
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        pages = int(db.execute("PRAGMA page_count").fetchone()[0])
        free = int(db.execute("PRAGMA freelist_count").fetchone()[0])
        return (pages - free) * int(db.execute("PRAGMA page_size").fetchone()[0])


def explain(database: Path) -> dict[str, list[str]]:
    with closing(sqlite3.connect(database)) as connection:
        return {
            label: [
                detail
                for _, _, _, detail in connection.execute("EXPLAIN QUERY PLAN " + sql, parameters)
            ]
            for label, (sql, parameters) in PLAN_QUERIES.items()
        }


def run_pass(index: SymbolIndex, root: Path, cases: Sequence[Case]) -> ReplayPass:
    responses: list[str] = []
    request_ns: list[int] = []
    pass_start = perf_counter_ns()
    for case in cases:
        started = perf_counter_ns()
        response = inspect_symbols(index, case.request, workspace_root=root)
        request_ns.append(perf_counter_ns() - started)
        responses.append(response)
    return ReplayPass(responses, request_ns, perf_counter_ns() - pass_start)


def wire_bytes(replayed: ReplayPass) -> list[bytes]:
    return [response.encode("utf-8") for response in replayed.responses]


def verify_parity(
    expected: Sequence[bytes], replayed: ReplayPass, cases: Sequence[Case], arm: str
) -> None:
    for position, (baseline, actual) in enumerate(zip(expected, wire_bytes(replayed), strict=True)):
        if actual != baseline:
            case = cases[position]
            raise ValueError(
                f"Wire response differs in arm {arm}, {case.group} {case.request.symbols}"
            )


def timings(samples: Sequence[int]) -> dict[str, float | int]:
    return {
        "samples": len(samples),
        "median_ms": median(samples) / 1e6,
        "p95_ms": sorted(samples)[ceil(len(samples) * 0.95) - 1] / 1e6,
    }


def replay(root: Path, scratch: Path, sql_counts: bool) -> dict[str, object]:
    baseline = scratch / "baseline.db"
    candidate = scratch / "candidate.db"
    source_uri = db_file_path(root).resolve().as_uri() + "?mode=ro"
    with (
        closing(sqlite3.connect(source_uri, uri=True)) as source,
        closing(sqlite3.connect(baseline)) as original,
        closing(sqlite3.connect(candidate)) as modified,
    ):
        source.backup(original)
        original.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")
        original.backup(modified)
        cases = select_cases(original)
        started = perf_counter_ns()
        modified.execute(CREATE_INDEX)
        modified.commit()
        build_ms = (perf_counter_ns() - started) / 1e6

    databases = {"A": baseline, "B": candidate}
    sizes = {arm: database.stat().st_size for arm, database in databases.items()}
    plans = {arm: explain(database) for arm, database in databases.items()}
    indexes = {arm: SnapshotIndex(database) for arm, database in databases.items()}
    expected = wire_bytes(run_pass(indexes["A"], root, cases))
    verify_parity(expected, run_pass(indexes["B"], root, cases), cases, "B")

    digest = sha256()
    for response in expected:
        digest.update(len(response).to_bytes(8, "big"))
        digest.update(response)

    groups = {
        group: [position for position, case in enumerate(cases) if case.group == group]
        for group in CASE_QUERIES
    }
    groups = {group: positions for group, positions in groups.items() if positions}
    samples: dict[str, list[int]] = {arm: [] for arm in databases}
    group_samples: dict[str, dict[str, list[int]]] = {
        group: {arm: [] for arm in databases} for group in groups
    }
    passes = []
    for arm in PASSES:
        measured = run_pass(indexes[arm], root, cases)
        verify_parity(expected, measured, cases, arm)
        samples[arm].extend(measured.request_ns)
        group_totals = {}
        for group, positions in groups.items():
            group_times = [measured.request_ns[position] for position in positions]
            group_samples[group][arm].extend(group_times)
            group_totals[group] = sum(group_times) / 1e6
        passes.append({"arm": arm, "total_ms": measured.total_ns / 1e6, "group_ms": group_totals})

    report: dict[str, object] = {
        "sqlite_version": sqlite3.sqlite_version,
        "workspace": str(root),
        "database_bytes": sizes,
        "used_bytes": {arm: used_bytes(path) for arm, path in databases.items()},
        "index_build_ms": build_ms,
        "plans": plans,
        "wire_byte_equal": True,
        "wire_sha256": digest.hexdigest(),
        "cases": len(cases),
        "case_counts": {group: len(positions) for group, positions in groups.items()},
        "passes": passes,
        "request_ms": {arm: timings(values) for arm, values in samples.items()},
        "group_request_ms": {
            group: {arm: timings(values) for arm, values in arms.items()}
            for group, arms in group_samples.items()
        },
    }
    if sql_counts:
        statement_counts = {}
        for arm, database in databases.items():
            index = CountingIndex(database)
            before = index.statements
            verify_parity(expected, run_pass(index, root, cases), cases, arm)
            statement_counts[arm] = index.statements - before
        report["sql_statements"] = statement_counts
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--sql-counts", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="synapse-sql-replay-") as directory:
        report = replay(args.workspace.resolve(), Path(directory), args.sql_counts)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
