"""Replay full-width SQLite snapshots with text and local integer relation endpoints."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter_ns

from research.engine.cycle5 import probe
from research.engine.integer_keys import measure_queries
from synapse.core.index import schema
from synapse.core.indexing import index_workspace
from synapse.core.watch.worker import WatchWorker
from synapse.core.workspace import db_path

_STAGES = ("seed", "edited", "deleted")
_TABLES = ("files", "symbols", "relations", "python_import_facts", "index_meta")


def snapshots(root: Path, edit: Path) -> None:
    target = root / edit
    addition = probe(root, edit)
    assert not index_workspace(root, force=True).failed_files
    worker = WatchWorker(root)
    for stage in _STAGES:
        if stage == "edited":
            target.write_bytes(target.read_bytes() + addition)
            result = worker.apply_batch(reindex_paths=[edit.as_posix()], remove_paths=[])
            assert result.indexed_files == 1
        if stage == "deleted":
            target.unlink()
            result = worker.apply_batch(reindex_paths=[], remove_paths=[edit.as_posix()])
            assert result.removed_files == 1
        with (
            closing(sqlite3.connect(db_path(root))) as source,
            closing(sqlite3.connect(root.parent / stage)) as backup,
        ):
            source.backup(backup)


def attach(db: sqlite3.Connection, directory: Path) -> None:
    for stage in _STAGES:
        db.execute(f"ATTACH DATABASE ? AS {stage}", ((directory / stage).as_uri() + "?mode=ro",))


def changes(db: sqlite3.Connection, old: str, new: str, path: str) -> set[str]:
    """Get the replay set outside timing from the engine's actual persisted deltas."""
    files = {path}
    for table in ("relations", "python_import_facts"):
        for left, right in ((old, new), (new, old)):
            files.update(
                row[0]
                for row in db.execute(
                    f"SELECT DISTINCT file_id FROM (SELECT * FROM {left}.{table} "
                    f"EXCEPT SELECT * FROM {right}.{table})"
                )
            )
    return files


def layout(integer: bool) -> str:
    sql = schema._BASE_SCHEMA
    if integer:
        sql = sql.replace(
            "symbols (\n    id TEXT PRIMARY KEY,",
            "symbols (\n    k INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,",
        )
        for side in ("from", "to"):
            sql = sql.replace(
                f"{side}_symbol_id TEXT,",
                f"{side}_symbol_id INTEGER REFERENCES symbols(k) DEFERRABLE INITIALLY DEFERRED,",
            )
        assert sql.count("REFERENCES symbols(k)") == 2 and "AUTOINCREMENT" in sql
    return sql + schema._RELATION_INDEX_SQL + ";"


def relation_select(db: sqlite3.Connection, source: str, *, encode: bool) -> str:
    names = [row[1] for row in db.execute("PRAGMA seed.table_info(relations)")]
    key, result = ("id", "k") if encode else ("k", "id")
    expressions = {"from_symbol_id": f"a.{result}", "to_symbol_id": f"b.{result}"}
    fields = ",".join(expressions.get(name, f"r.{name}") for name in names)
    return (
        f"SELECT {fields} FROM {source}.relations r "
        f"LEFT JOIN main.symbols a ON a.{key}=r.from_symbol_id "
        f"LEFT JOIN main.symbols b ON b.{key}=r.to_symbol_id"
    )


def replay(db: sqlite3.Connection, stage: str, path: str, *, integer: bool) -> None:
    full = stage == "seed"
    if not full:
        if integer:
            db.execute("DELETE FROM retained")
            db.execute("INSERT INTO retained SELECT id,k FROM symbols WHERE file_id=?", (path,))
        db.execute("DELETE FROM files WHERE id=?", (path,))
        for table in ("relations", "python_import_facts"):
            db.execute(f"DELETE FROM {table} WHERE file_id IN touched")
        db.execute("DELETE FROM index_meta")
    db.execute(f"INSERT INTO index_meta SELECT * FROM {stage}.index_meta")
    where = "" if full else " WHERE id=?"
    params = () if full else (path,)
    db.execute(f"INSERT INTO files SELECT * FROM {stage}.files{where}", params)
    symbols = f"SELECT * FROM {stage}.symbols"
    if integer:
        symbols = (
            f"SELECT NULL,s.* FROM {stage}.symbols s"
            if full
            else (f"SELECT t.k,s.* FROM {stage}.symbols s LEFT JOIN retained t ON t.id=s.id")
        )
    db.execute("INSERT INTO symbols " + symbols + ("" if full else " WHERE file_id=?"), params)
    affected = "" if full else " WHERE file_id IN touched"
    db.execute(
        f"INSERT INTO python_import_facts SELECT * FROM {stage}.python_import_facts{affected}"
    )
    edges = (
        relation_select(db, stage, encode=True)
        if integer
        else f"SELECT r.* FROM {stage}.relations r"
    )
    db.execute("INSERT INTO relations " + edges + ("" if full else " WHERE r.file_id IN touched"))
    if full:
        schema.create_secondary_indexes(db)


def fingerprint(db: sqlite3.Connection, stage: str, *, integer: bool = False) -> str:
    sha = hashlib.sha256()
    for table in _TABLES:
        order = {"index_meta": "key", "python_import_facts": "file_id,kind,value"}.get(table, "id")
        query = f"SELECT * FROM {stage}.{table}"
        if integer and table == "relations":
            query = relation_select(db, stage, encode=False)
            order = "r.id"
        for row in db.execute(f"{query} ORDER BY {order}"):
            sha.update(repr(row[1:] if integer and table == "symbols" else row).encode())
    return sha.hexdigest()


def lookups(db: sqlite3.Connection, *, integer: bool) -> str:
    query = relation_select(db, "main", encode=False) if integer else "SELECT r.* FROM relations r"
    target_key = "(SELECT k FROM symbols WHERE id=?)" if integer else "?"
    query += f" WHERE r.to_symbol_id={target_key} ORDER BY r.id LIMIT 10"
    timing, answers = measure_queries(db, "seed", query)
    print(
        json.dumps(
            dict(
                integer=integer,
                queries=len(timing),
                p50_us=median(timing),
                p95_us=quantiles(timing, n=100)[94],
            )
        ),
        flush=True,
    )
    return answers


def run(
    output: Path,
    path: str,
    expected: dict[str, str],
    touched: dict[str, set[str]],
    *,
    integer: bool,
) -> str:
    with closing(sqlite3.connect(output, uri=True)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        attach(db, output.parent)
        db.execute("CREATE TEMP TABLE retained(id TEXT PRIMARY KEY,k INTEGER)")
        db.execute("CREATE TEMP TABLE touched(id TEXT PRIMARY KEY)")
        for stage in _STAGES:
            if stage != "seed":
                with db:
                    db.execute("DELETE FROM touched")
                    db.executemany(
                        "INSERT INTO touched VALUES (?)", [(p,) for p in sorted(touched[stage])]
                    )
            file_hash = "SELECT content_hash FROM files WHERE id=?"
            with closing(sqlite3.connect(output.as_uri() + "?mode=ro", uri=True)) as reader:
                if stage != "seed":
                    reader.execute("BEGIN")
                    old_hash = reader.execute(file_hash, (path,)).fetchone()
                    assert old_hash is not None
                start = perf_counter_ns()
                if stage == "seed":
                    db.executescript(layout(integer))
                with db:
                    replay(db, stage, path, integer=integer)
                ms = (perf_counter_ns() - start) / 1e6
                if stage != "seed":
                    assert reader.execute(file_hash, (path,)).fetchone() == old_hash
                    reader.rollback()
                    assert reader.execute(file_hash, (path,)).fetchone() != old_hash
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            with db:
                db.execute("INSERT INTO symbols_fts(symbols_fts,rank) VALUES('integrity-check',1)")
            assert fingerprint(db, "main", integer=integer) == expected[stage], stage
            print(
                json.dumps(
                    dict(
                        integer=integer,
                        stage=stage,
                        ms=ms,
                        bytes=output.stat().st_size,
                        files=len(touched[stage]) if stage in touched else None,
                    )
                ),
                flush=True,
            )
            if stage == "seed":
                answers = lookups(db, integer=integer)
                target = db.execute(
                    "SELECT to_symbol_id FROM seed.relations WHERE to_symbol_id IS NOT NULL LIMIT 1"
                ).fetchone()
                # Legacy readers bind stable strings directly to the endpoint column.
                legacy = db.execute("SELECT 1 FROM relations WHERE to_symbol_id=? LIMIT 1", target)
                assert (legacy.fetchone() is None) == integer
                db.execute("DELETE FROM files WHERE id=?", (path,))
                db.rollback()
                assert fingerprint(db, "main", integer=integer) == expected[stage]
        return answers


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("edit", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp).resolve()
        os.environ["SYNAPSE_DATA_DIR"] = str(directory / "data")
        os.environ["SYNAPSE_NO_IGNORE_BOOTSTRAP"] = "1"
        root = shutil.copytree(args.corpus, directory / "tree", symlinks=True)
        snapshots(root, args.edit)
        path = args.edit.as_posix()
        with closing(sqlite3.connect(":memory:", uri=True)) as db:
            attach(db, directory)
            expected = {stage: fingerprint(db, stage) for stage in _STAGES}
            touched = {
                stage: changes(db, previous, stage, path)
                for previous, stage in zip(_STAGES, _STAGES[1:], strict=False)
            }
        results = [
            run(directory / f"arm-{i}", path, expected, touched, integer=arm)
            for i, arm in enumerate((False, True, True, False))
        ]
        assert len(set(results)) == 1


if __name__ == "__main__":
    main()
