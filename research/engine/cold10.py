"""Time a single forced build, then verify the published graph and FTS index."""

import argparse
import hashlib
import json
import os
import resource
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from time import perf_counter, process_time

import synapse
from research.engine.cycle5 import graph, phases
from research.engine.incremental import map_digest
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path


def input_digest(database: Path) -> str:
    """Check that each build indexed the same paths, languages and bytes."""
    digest = hashlib.sha256()
    with closing(sqlite3.connect(database)) as conn:
        for row in conn.execute("SELECT path, language, content_hash FROM files ORDER BY path"):
            digest.update(repr(row).encode())
    return digest.hexdigest()


def search_digest(database: Path) -> str:
    """Check all postings against external content, then sample ranked searches."""
    digest = hashlib.sha256()
    with closing(sqlite3.connect(database)) as conn:
        assert conn.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        conn.execute("INSERT INTO symbols_fts(symbols_fts, rank) VALUES('integrity-check', 1)")
        for query in ('"dispose"', "editor*", "test", "index*", "name : get*", "browser AND file"):
            rows = conn.execute(
                "SELECT rowid, rank FROM symbols_fts WHERE symbols_fts MATCH ? "
                "ORDER BY rank, rowid LIMIT 100",
                (query,),
            )
            digest.update(repr(rows.fetchall()).encode())
    return digest.hexdigest()


def measure(root: Path) -> None:
    with tempfile.TemporaryDirectory() as data:
        os.environ["SYNAPSE_DATA_DIR"] = data
        os.environ["SYNAPSE_NO_IGNORE_BOOTSTRAP"] = "1"
        with phases(True) as costs:
            start, cpu = perf_counter(), process_time()
            stats = index_workspace(root, force=True)
            wall, used = perf_counter() - start, process_time() - cpu
        assert stats.indexed_files and not stats.failed_files
        database = db_path(root)
        print(
            json.dumps(
                dict(
                    source=str(Path(synapse.__file__).resolve().parents[1]),
                    files=stats.indexed_files,
                    wall=wall,
                    cpu=used,
                    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    phases_us=costs,
                    size=database.stat().st_size,
                    inputs=input_digest(database),
                    graph=graph(database),
                    repo_map=map_digest(database),
                    search=search_digest(database),
                )
            )
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions for index checks")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    measure(parser.parse_args().corpus.resolve(strict=True))
