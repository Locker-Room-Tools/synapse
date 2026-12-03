"""Measure one fresh schema arm on a pinned nested VS Code TypeScript sample."""

import argparse
import csv
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from collections import Counter
from collections.abc import Callable
from contextlib import ExitStack, closing
from functools import wraps
from pathlib import Path
from time import perf_counter, process_time
from typing import Any
from unittest.mock import patch

from synapse import __version__
from synapse.core.index import SymbolIndex, schema, writes
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path

MANIFESTS = {
    256: "1111e79edf6044655b206c43ac7dbe792384bc528e08a50ecf45e6f6d3a54790",
    1024: "9e9f8c1e50ae07247ebbec5c8d4e4a3a837865408010475f981cf46aae54163e",
    4096: "32c3d9f08cdc7097bd6887ec443ac548925917f16c9b07543d0e39482f1dd681",
}
EDIT_PATH = "src/vs/platform/agentHost/common/logRedaction.ts"
INDEX_NAME = "idx_relations_file_id_kind"
DDL = f"CREATE INDEX IF NOT EXISTS {INDEX_NAME} ON relations(file_id, kind);"


def copy_sample(source: Path, root: Path, count: int) -> None:
    paths = (p.relative_to(source) for p in (source / "src/vs").rglob("*.ts"))
    selected = sorted(paths, key=lambda p: hashlib.sha256(p.as_posix().encode()).digest())[:count]
    digest = hashlib.sha256()
    for path in sorted(selected):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / path, target)
        digest.update(
            path.as_posix().encode() + b"\0" + hashlib.sha256(target.read_bytes()).digest()
        )
    assert len(selected) == count and digest.hexdigest() == MANIFESTS[count]


def timed(original: Callable[..., Any], times: Counter[str]) -> Callable[..., Any]:
    @wraps(original)
    def measured(*args: Any, **kwargs: Any) -> Any:
        start = perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            times[original.__name__] += perf_counter() - start

    return measured


def snapshot(dbfile: Path, candidate: bool) -> dict[str, Any]:
    result: dict[str, Any] = {}
    with closing(sqlite3.connect(dbfile)) as db:
        busy, _, _ = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        assert busy == 0
        for field, query in (
            ("files", "SELECT id, path, language, content_hash FROM files ORDER BY id"),
            ("symbols", "SELECT * FROM symbols ORDER BY id"),
            ("relations", "SELECT * FROM relations ORDER BY id"),
        ):
            digest = hashlib.sha256()
            count = 0
            for row in db.execute(query):
                count += 1
                digest.update(json.dumps(row).encode() + b"\n")
            result[field] = count
            result[field + "_sha256"] = digest.hexdigest()
        for key, where, args in (
            ("delete_file_plan", "file_id=?", (EDIT_PATH,)),
            ("delete_refs_plan", "file_id=? AND kind=?", (EDIT_PATH, "references")),
        ):
            plan = db.execute("EXPLAIN QUERY PLAN DELETE FROM relations WHERE " + where, args)
            result[key] = " | ".join(row[-1] for row in plan)
            assert (INDEX_NAME in result[key]) == candidate
    result["db_bytes"] = dbfile.stat().st_size
    return result


def run(source: Path, count: int, arm: str, repeat: int, output: Path) -> None:
    assert __version__ == "0.6.7"
    candidate = arm == "index"
    with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
        root = Path(temp) / "workspace"
        os.environ.update(SYNAPSE_DATA_DIR=temp + "/data", XDG_CONFIG_HOME=temp + "/config")
        copy_sample(source, root, count)
        path = root / EDIT_PATH
        original = path.read_bytes()
        times: Counter[str] = Counter()
        for owner, name in (
            (SymbolIndex, "replace_symbols_for_file"),
            (SymbolIndex, "add_relations_for_file"),
            (writes, "_insert_relation_rows"),
        ):
            stack.enter_context(patch.object(owner, name, timed(getattr(owner, name), times)))
        if candidate:
            stack.enter_context(patch.object(schema, "SCHEMA", schema.SCHEMA + "\n" + DDL))
        initial: dict[str, Any] = {}
        for phase in ("cold", "edit", "revert", "remove", "restore"):
            if phase == "edit":
                path.write_bytes(
                    original + b"\nexport function synapseProbe() { return String(42); }\n"
                )
            elif phase in {"revert", "restore"}:
                path.write_bytes(original)
            elif phase == "remove":
                path.unlink()
            times.clear()
            wall, cpu = perf_counter(), process_time()
            stats = index_workspace(root)
            wall, cpu = perf_counter() - wall, process_time() - cpu
            assert stats.failed_files == 0
            assert stats.indexed_files == {"cold": count, "remove": 0}.get(phase, 1)
            assert stats.removed_files == int(phase == "remove")
            state = snapshot(db_path(root), candidate)
            if phase == "cold":
                initial = state
            elif phase in {"revert", "restore"}:
                assert all(state[k] == initial[k] for k in initial if k.endswith("_sha256"))
            elif phase == "edit":
                assert state["symbols"] == initial["symbols"] + 1
            row = {
                "sample": count,
                "arm": arm,
                "repeat": repeat,
                "phase": phase,
                "wall_s": round(wall, 4),
                "cpu_s": round(cpu, 4),
                "symbol_write_s": round(times["replace_symbols_for_file"], 4),
                "reference_write_s": round(times["add_relations_for_file"], 4),
                "relation_insert_s": round(times["_insert_relation_rows"], 4),
                **state,
            }
            header = not output.exists()
            if not header:
                with output.open(newline="") as stream:
                    for recorded in csv.DictReader(stream):
                        if int(recorded["sample"]) == count and recorded["phase"] == phase:
                            assert all(
                                state[key] == recorded[key]
                                for key in state
                                if key.endswith("_sha256")
                            )
                            assert (recorded["arm"], int(recorded["repeat"])) != (arm, repeat)
            with output.open("a", newline="") as stream:
                writer = csv.DictWriter(stream, row.keys(), lineterminator="\n")
                if header:
                    writer.writeheader()
                writer.writerow(row)
            print(count, arm, repeat, phase, row["wall_s"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("count", type=int, choices=MANIFESTS)
    parser.add_argument("arm", choices=("baseline", "index"))
    parser.add_argument("repeat", type=int)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.source.resolve(), args.count, args.arm, args.repeat, args.output)
