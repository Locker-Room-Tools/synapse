"""Measure one fresh full VS Code index with the released Synapse 0.6.7 wheel."""

import argparse
import hashlib
import json
import os
import platform
import sqlite3
import time
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from synapse import __version__
from synapse.core.index import schema
from synapse.core.indexing import index_workspace, iter_source_files
from synapse.core.workspace import db_path


def run(root: Path, data: Path, candidate: bool) -> None:
    assert __version__ == "0.6.7"
    data.mkdir(parents=True, exist_ok=False)
    os.environ.update(SYNAPSE_DATA_DIR=str(data), XDG_CONFIG_HOME=str(data / "config"))
    assert not db_path(root).exists()
    paths = sorted(p.relative_to(root).as_posix() for p in iter_source_files(root))
    assert len(paths) == 16733
    manifest = hashlib.sha256()
    for path in paths:
        manifest.update(path.encode() + b"\0" + hashlib.sha256((root / path).read_bytes()).digest())
    assert (
        manifest.hexdigest() == "ead29252218884ff72af04758eea6211909fe4179d0d03460fa9bb785caea6c6"
    )
    if candidate:
        schema.SCHEMA += """
            CREATE INDEX IF NOT EXISTS idx_relations_file_id_kind ON relations(file_id, kind);
        """
    wall, cpu = time.perf_counter(), time.process_time()
    stats = index_workspace(root)
    stats_record = asdict(stats)
    del stats_record["workspace_path"]
    rec = {
        "mode": "candidate" if candidate else "baseline",
        "wall_s": round(time.perf_counter() - wall, 3),
        "cpu_s": round(time.process_time() - cpu, 3),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "tree_sitter": version("tree-sitter"),
        "language_pack": version("tree-sitter-language-pack"),
        "manifest_sha256": manifest.hexdigest(),
        "stats": stats_record,
    }
    assert stats.indexed_files == len(paths) and stats.failed_files == 0
    file = db_path(root)
    with sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True) as db:
        assert (
            bool(
                db.execute(
                    "SELECT count(*) FROM sqlite_schema WHERE name='idx_relations_file_id_kind'"
                ).fetchone()[0]
            )
            == candidate
        )
        assert [p for (p,) in db.execute("SELECT path FROM files ORDER BY path")] == paths
        rec["database_bytes"] = (
            db.execute("PRAGMA page_size").fetchone()[0]
            * db.execute("PRAGMA page_count").fetchone()[0]
        )
        tables = {}
        for name, sql in {
            "files": "SELECT id, path, language, content_hash FROM files ORDER BY id",
            "symbols": "SELECT * FROM symbols ORDER BY id",
            "relations": "SELECT * FROM relations ORDER BY id",
        }.items():
            digest = hashlib.sha256()
            count = 0
            for row in db.execute(sql):
                digest.update(json.dumps(row, separators=(",", ":")).encode() + b"\n")
                count += 1
            tables[name] = {"rows": count, "sha256": digest.hexdigest()}
        rec["tables"] = tables
    print(json.dumps(rec, sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("new_data_directory", type=Path)
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    run(args.checkout.resolve(), args.new_data_directory.resolve(), args.candidate)
