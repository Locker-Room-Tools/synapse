"""Measure secondary-index deferral on disposable copies of local workspaces."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from contextlib import closing
from dataclasses import asdict
from itertools import batched, chain
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from synapse.core.index import SymbolIndex, schema, writes
from synapse.core.indexing import IndexStats, index_workspace, pipeline
from synapse.core.indexing.crawler import iter_source_files
from synapse.core.workspace import DATA_ROOT_ENV_VAR, db_path

PROBE = "synapse_deferred_index_probe"
EDIT = {
    ".py": f"\n\ndef {PROBE}() -> None:\n    {PROBE}()\n",
    ".ts": f"\nfunction {PROBE}(): void {{ {PROBE}(); }}\n",
}
RETAINED = ("idx_symbols_file_id", "idx_relations_file_id_kind")
DEFERRED_NAMES = {line.split()[5] for line in schema._SECONDARY_INDEX_STATEMENTS}
TABLE_QUERIES = {
    "files": "SELECT id,path,language,project_root,content_hash FROM files ORDER BY id",
    "symbols": "SELECT * FROM symbols ORDER BY id",
    "relations": "SELECT * FROM relations ORDER BY id",
    "python_import_facts": "SELECT * FROM python_import_facts ORDER BY file_id,kind,value",
    "index_meta": "SELECT * FROM index_meta ORDER BY key",
    "schema": "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name",
}


def snapshot(database: Path, *, edited: bool) -> dict[str, object]:
    with closing(sqlite3.connect(database)) as connection, connection:
        assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        connection.execute(
            "INSERT INTO symbols_fts(symbols_fts, rank) VALUES ('integrity-check', 1)"
        )
        names = {
            name
            for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
        assert DEFERRED_NAMES.union(RETAINED, {"idx_symbols_handle"}) <= names
        if edited:
            assert connection.execute("SELECT 1 FROM symbols WHERE name = ?", (PROBE,)).fetchone()
            assert connection.execute(
                "SELECT 1 FROM relations WHERE to_name = ?", (PROBE,)
            ).fetchone()
        tables = {}
        for table, query in TABLE_QUERIES.items():
            digest = hashlib.sha256()
            count = 0
            for row in connection.execute(query):
                digest.update(json.dumps(row).encode())
                digest.update(b"\n")
                count += 1
            tables[table] = {"rows": count, "sha256": digest.hexdigest()}
    return {"tables": tables, "indexes": sorted(names), "integrity": "ok"}


def build_deferred(root: Path) -> tuple[IndexStats, float]:
    """Time the production index creation step on a disposable workspace."""
    index_seconds = 0.0
    restore = schema.create_secondary_indexes

    def timed_restore(connection: sqlite3.Connection) -> None:
        nonlocal index_seconds
        present = {
            name
            for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
        assert DEFERRED_NAMES and DEFERRED_NAMES.isdisjoint(present)
        start = perf_counter()
        restore(connection)
        index_seconds = perf_counter() - start

    with patch.object(pipeline, "create_secondary_indexes", timed_restore):
        stats = index_workspace(root, force=True)
    assert index_seconds > 0
    return stats, index_seconds


def build_eager(root: Path) -> IndexStats:
    """Use the ordinary complete schema and omit the forced rebuild's final DDL."""

    def eager(path: Path, *, defer_secondary_indexes: bool) -> SymbolIndex:
        assert defer_secondary_indexes
        return SymbolIndex(path)

    def verify_eager(connection: sqlite3.Connection) -> None:
        present = {
            name
            for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
        assert present >= DEFERRED_NAMES

    with (
        patch.object(pipeline, "SymbolIndex", eager),
        patch.object(pipeline, "create_secondary_indexes", verify_eager),
    ):
        return index_workspace(root, force=True)


def run_arm(root: Path, edit_path: Path, arm: str) -> dict[str, object]:
    """Build into a fresh SYNAPSE_DATA_DIR and restore the caller's scratch source edit."""
    database = db_path(root)
    assert not database.exists(), database
    start = perf_counter()
    if arm == "B":
        cold, index_seconds = build_deferred(root)
    else:
        cold, index_seconds = build_eager(root), 0.0
    cold_seconds = perf_counter() - start
    peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    cold_bytes = database.stat().st_size
    assert cold.failed_files == 0 and cold.indexed_files > 0, cold
    cold_snapshot = snapshot(database, edited=False)

    original = edit_path.read_bytes()
    try:
        edit_path.write_bytes(original + EDIT[edit_path.suffix].encode())
        start = perf_counter()
        edited = index_workspace(root)
        edited_seconds = perf_counter() - start
        assert edited.failed_files == 0 and edited.indexed_files == 1, edited
        edited_snapshot = snapshot(database, edited=True)
    finally:
        edit_path.write_bytes(original)
    return {
        "arm": arm,
        "edit_file": edit_path.relative_to(root).as_posix(),
        "cold": {
            "seconds": cold_seconds,
            "peak_rss_bytes": peak_rss if sys.platform == "darwin" else peak_rss * 1024,
            "deferred_create_seconds": index_seconds,
            "database_bytes": cold_bytes,
            "stats": asdict(cold),
            "snapshot": cold_snapshot,
        },
        "edited": {
            "seconds": edited_seconds,
            "database_bytes": database.stat().st_size,
            "stats": asdict(edited),
            "snapshot": edited_snapshot,
        },
    }


def insert_relations_baseline(
    connection: sqlite3.Connection, rows: Sequence[tuple[object, ...]]
) -> None:
    if rows:
        connection.executemany(
            """
            INSERT OR REPLACE INTO relations (
                id, file_id, kind, from_symbol_id, to_symbol_id, from_file_path,
                to_file_path, to_name, source, confidence, start_line, start_byte_col, resolution,
                usage_kind, to_qualified_name
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )


def insert_relations_cycle_three(
    connection: sqlite3.Connection,
    rows: Sequence[tuple[object, ...]],
) -> None:
    if not rows:
        return
    variable_limit = connection.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER)
    batch_size = min(64, variable_limit // writes._RELATION_COLUMN_COUNT)
    if batch_size < 2:
        connection.executemany(writes._RELATION_INSERT + writes._RELATION_PLACEHOLDERS, rows)
        return
    for batch in batched(rows, batch_size):
        statement = writes._RELATION_INSERT + ", ".join(
            [writes._RELATION_PLACEHOLDERS] * len(batch)
        )
        connection.execute(statement, tuple(chain.from_iterable(batch)))


def validate_edit_path(root: Path, edit_path: Path) -> bool:
    return (
        edit_path.suffix in EDIT
        and edit_path.resolve().is_relative_to(root)
        and edit_path.is_file()
        and not edit_path.is_symlink()
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument(
        "--edit-file", type=Path, help="Workspace-relative Python or TypeScript file"
    )
    parser.add_argument("--reverse", action="store_true", help="Run B before A")
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument(
        "--bounded", action="store_true", help="Compare bounded SQL shapes to the cycle 3 writer"
    )
    variant.add_argument("--bulk", action="store_true", help="Compare 64-row relation inserts")
    variant.add_argument(
        "--after-bulk",
        action="store_true",
        help="Compare index deferral with batching in both arms",
    )
    parser.add_argument("--arm", choices=("A", "B"), help=argparse.SUPPRESS)
    options = parser.parse_args()
    root = options.workspace.resolve(strict=True)
    if options.arm:
        if (
            root.name != "workspace"
            or root.parent.parent != Path(tempfile.gettempdir()).resolve()
            or not root.parent.name.startswith("synapse-defer-indexes-")
            or os.environ.get(DATA_ROOT_ENV_VAR) != str(root.parent / options.arm)
            or options.edit_file is None
            or not validate_edit_path(root, root / options.edit_file)
        ):
            parser.error("Benchmark arms require the scratch workspace created by the driver")
        target = root / options.edit_file
        if options.after_bulk:
            result = run_arm(root, target, options.arm)
        elif (options.bulk or options.bounded) and options.arm == "B":
            result = run_arm(root, target, "A")
            result["arm"] = "B"
        else:
            control = insert_relations_cycle_three if options.bounded else insert_relations_baseline
            with patch.object(writes, "_insert_relation_rows", control):
                result = run_arm(root, target, options.arm)
        print(json.dumps(result))
        return
    with tempfile.TemporaryDirectory(prefix="synapse-defer-indexes-") as directory:
        scratch = Path(directory).resolve()
        copy = scratch / "workspace"
        shutil.copytree(root, copy, symlinks=True)
        edit_path = options.edit_file
        if edit_path is None:
            edit_path = next(
                path.relative_to(copy)
                for path in sorted(iter_source_files(copy))
                if path.suffix in EDIT and not path.name.endswith(".d.ts") and not path.is_symlink()
            )
        target = copy / edit_path
        if not validate_edit_path(copy, target):
            parser.error("--edit-file must name a Python or TypeScript file inside the workspace")
        results = {}
        for arm in "BA" if options.reverse else "AB":
            command = [sys.executable, __file__, str(copy), "--edit-file", str(edit_path)]
            command.extend(("--arm", arm))
            if options.bounded:
                command.append("--bounded")
            if options.bulk:
                command.append("--bulk")
            if options.after_bulk:
                command.append("--after-bulk")
            process = subprocess.run(
                command,
                env={
                    **os.environ,
                    DATA_ROOT_ENV_VAR: str(scratch / arm),
                    "SYNAPSE_NO_IGNORE_BOOTSTRAP": "1",
                },
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            )
            results[arm] = json.loads(process.stdout)
        parity = {
            phase: results["A"][phase]["snapshot"] == results["B"][phase]["snapshot"]
            for phase in ("cold", "edited")
        }
        candidate = "deferred-indexes"
        if options.bulk or options.bounded:
            candidate = "bounded" if options.bounded else "bulk"
        report = {
            "workspace": str(root),
            "candidate": candidate,
            "batched_control": options.after_bulk or options.bounded,
            "parity": parity,
            "results": results,
        }
        print(json.dumps(report, indent=2))
        if not all(parity.values()):
            sys.exit(1)


if __name__ == "__main__":
    main()
