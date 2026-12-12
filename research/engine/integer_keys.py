"""Model relation endpoint keys on disposable SQLite projections of a local index."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter_ns

from synapse.core.workspace import db_path


def digest(cursor: sqlite3.Cursor) -> str:
    sha = hashlib.sha256()
    for row in cursor:
        sha.update(repr(row).encode())
    return sha.hexdigest()


def measure_queries(db: sqlite3.Connection, source: str, statement: str) -> tuple[list[float], str]:
    """Sample high and low fan-in targets after one untimed pass."""
    targets = [
        row[0]
        for direction in ("DESC", "ASC")
        for row in db.execute(f"""
        SELECT to_symbol_id FROM {source}.relations WHERE to_symbol_id IS NOT NULL
        GROUP BY to_symbol_id ORDER BY count(*) {direction},to_symbol_id LIMIT 64""")
    ]
    if not targets:
        raise ValueError("This benchmark requires resolved relation endpoints")
    timing = []
    answers = hashlib.sha256()
    for iteration in range(9):
        for target in targets:
            start = perf_counter_ns()
            rows = db.execute(statement, (target,)).fetchall()
            elapsed = perf_counter_ns() - start
            if iteration:
                timing.append(elapsed / 1000)
            answers.update(repr(rows).encode())
    return timing, answers.hexdigest()


def run(database: Path, output: Path, *, integer: bool) -> tuple[str, str]:
    with closing(sqlite3.connect(output, uri=True)) as db:
        db.execute("ATTACH DATABASE ? AS old", (database.as_uri() + "?mode=ro",))
        source = digest(
            db.execute("SELECT id,from_symbol_id,to_symbol_id FROM old.relations ORDER BY id")
        )
        start = perf_counter_ns()
        with db:
            db.execute("CREATE TABLE nodes (k INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE)")
            db.execute("INSERT INTO nodes(id) SELECT id FROM old.symbols ORDER BY id")
            kind = "INTEGER" if integer else "TEXT"
            db.execute(f"CREATE TABLE edges (id TEXT PRIMARY KEY, src {kind}, dst {kind})")
            if integer:
                db.execute("""INSERT INTO edges
                    SELECT r.id,a.k,b.k FROM old.relations r
                    LEFT JOIN nodes a ON a.id=r.from_symbol_id
                    LEFT JOIN nodes b ON b.id=r.to_symbol_id""")
            else:
                db.execute(
                    "INSERT INTO edges SELECT id,from_symbol_id,to_symbol_id FROM old.relations"
                )
            db.execute("CREATE INDEX incoming ON edges(dst)")
            db.execute("CREATE INDEX outgoing ON edges(src)")
        build_ms = (perf_counter_ns() - start) / 1e6
        key = "k" if integer else "id"
        projected = digest(
            db.execute(f"""
            SELECT e.id,a.id,b.id FROM edges e
            LEFT JOIN nodes a ON a.{key}=e.src
            LEFT JOIN nodes b ON b.{key}=e.dst ORDER BY e.id""")
        )
        assert source == projected, "Detected an orphan or changed endpoint"
        lookup = "(SELECT k FROM nodes WHERE id=?)" if integer else "?"
        statement = f"""SELECT e.id,a.id FROM edges e LEFT JOIN nodes a ON a.{key}=e.src
            WHERE e.dst={lookup} ORDER BY e.id LIMIT 10"""
        timing, answers = measure_queries(db, "old", statement)
        print(
            json.dumps(
                dict(
                    integer=integer,
                    build_ms=build_ms,
                    bytes=output.stat().st_size,
                    queries=len(timing),
                    p50_us=median(timing),
                    p95_us=quantiles(timing, n=100)[94],
                    graph=projected,
                    results=answers,
                )
            )
        )
        return projected, answers


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    source = db_path(args.workspace.resolve())
    if not source.is_file():
        parser.error("Supply a local indexed workspace")
    with tempfile.TemporaryDirectory() as temp:
        results = [
            run(source, Path(temp) / str(i), integer=arm)
            for i, arm in enumerate((False, True, True, False))
        ]
        assert len(set(results)) == 1


if __name__ == "__main__":
    main()
