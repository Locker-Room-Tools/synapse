"""Profile one cold 0.6.7 index of a deterministic VS Code TypeScript sample."""

import cProfile
import hashlib
import json
import os
import pstats
import shutil
import sqlite3
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from time import perf_counter, process_time

from synapse import __version__
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path


def measure(checkout: Path, mode: str) -> None:
    assert __version__ == "0.6.7" and mode in {"plain", "profile"}
    paths = (p.relative_to(checkout) for p in (checkout / "src/vs").rglob("*.ts"))
    sample = sorted(paths, key=lambda p: hashlib.sha256(p.as_posix().encode()).digest())[:256]
    assert len(sample) == 256
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "workspace"
        os.environ.update(SYNAPSE_DATA_DIR=temp + "/data", XDG_CONFIG_HOME=temp + "/config")
        manifest = hashlib.sha256()
        for rel in sorted(sample):
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(checkout / rel, dst)
            manifest.update(
                rel.as_posix().encode() + b"\0" + hashlib.sha256(dst.read_bytes()).digest()
            )
        assert (
            manifest.hexdigest()
            == "1111e79edf6044655b206c43ac7dbe792384bc528e08a50ecf45e6f6d3a54790"
        )
        profiler = cProfile.Profile()
        wall, cpu = perf_counter(), process_time()
        if mode == "profile":
            profiler.enable()
        result = index_workspace(root)
        if mode == "profile":
            profiler.disable()
        wall, cpu = perf_counter() - wall, process_time() - cpu
        assert result.indexed_files == 256 and result.failed_files == 0
        digest = hashlib.sha256()
        with sqlite3.connect(db_path(root)) as db:
            for sql in (
                "SELECT path, language, content_hash FROM files ORDER BY path",
                "SELECT * FROM symbols ORDER BY id",
                "SELECT * FROM relations ORDER BY id",
            ):
                for row in db.execute(sql):
                    digest.update(json.dumps(row).encode() + b"\n")
            relations = db.execute("SELECT count(*) FROM relations").fetchone()[0]
        record = dict(
            mode=mode,
            wall=round(wall, 4),
            cpu=round(cpu, 4),
            files=256,
            symbols=result.total_symbols,
            relations=relations,
            index_hash=digest.hexdigest(),
            manifest=manifest.hexdigest(),
            tree_sitter=version("tree-sitter"),
        )
        if mode == "profile":
            stats = pstats.Stats(profiler).stats
            # Inclusive times overlap for nested calls. Keep the two top-level
            # pipeline stages and give their children's times separately.
            stages = {
                ("pipeline.py", "index_source_file"),
                ("pipeline.py", "index_workspace"),
                ("parser.py", "parse_source"),
                ("references.py", "reconcile_affected_references"),
                ("parser.py", "build_reference_relations"),
                ("repo_map.py", "refresh_repo_map"),
                ("symbol_index.py", "add_relations_for_file"),
                ("parser.py", "_assign_containers"),
                ("parser.py", "_enclosing_symbol"),
            }
            record["stages"] = {
                name: round(entry[3], 4)
                for (filename, line, name), entry in stats.items()
                if (Path(filename).name, name) in stages and "/synapse/core/" in filename
            }
            record["top_self"] = [
                [Path(key[0]).name, key[2], entry[1], round(entry[2], 4)]
                for key, entry in sorted(stats.items(), key=lambda item: -item[1][2])[:10]
            ]
        print(json.dumps(record))


def probe(database: Path) -> None:
    path = "src/vs/workbench/api/browser/mainThreadCommands.ts"
    queries = (
        ("SELECT id FROM relations WHERE file_id=? AND kind=?", (path, "references")),
        (
            "SELECT id FROM relations WHERE file_id=? AND from_file_path=? AND kind=?",
            (path, path, "references"),
        ),
    )
    result_sets = []
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        for query, values in queries:
            plan = db.execute("EXPLAIN QUERY PLAN " + query, values).fetchall()
            blocks = 0

            def progress() -> int:
                nonlocal blocks
                blocks += 1
                return 0

            db.set_progress_handler(progress, 1000)
            rows = sorted(row[0] for row in db.execute(query, values))
            db.set_progress_handler(None, 0)
            print(json.dumps(dict(plan=plan, rows=len(rows), blocks_of_1000_vm_steps=blocks)))
            result_sets.append(rows)
    assert result_sets[0] and result_sets[0] == result_sets[1]


if __name__ == "__main__":
    if sys.argv[2] == "probe":
        probe(Path(sys.argv[1]))
    else:
        measure(Path(sys.argv[1]).resolve(), sys.argv[2])
