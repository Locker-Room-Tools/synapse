"""One isolated engine measurement. Run a fresh interpreter for each project and arm."""

import argparse
import hashlib
import json
import os
import resource
import sqlite3
import sys
import time
from contextlib import closing
from importlib import import_module
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from research.engine.multi45 import APPEND, EDITS, prepare
from synapse.core.index import INDEX_WRITER_CONTRACT_VERSION, SCHEMA_VERSION
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.watch.worker import WatchWorker
from synapse.core.workspace import db_file_path

PROJECTS = ("_pytest", "Dapper", "cobra", "json", "cJSON", "copilot")


def sources(project: str, root: Path, archives: Path, vscode: Path) -> tuple[Path, list[bytes]]:
    if project == "copilot":
        for path in (vscode / "src/vs/platform/agentHost/node/copilot").glob("*.ts"):
            copyfile(path, root / path.name)
        name, old, new = "copilotAgentSession.ts", "new Error", "new TypeError"
        addition = "export function Cycle50Probe() {}"
    elif project == "_pytest":
        package = Path(import_module("_pytest").__path__[0])
        for path in package.rglob("*.py"):
            dest = root / path.relative_to(package)
            dest.parent.mkdir(parents=True, exist_ok=True)
            copyfile(path, dest)
        name, old, new = EDITS[project]
        addition = APPEND[".py"]
    else:
        with patch.dict(EDITS, cJSON=("cJSON.c", "return NULL;", "return 0;")):
            prepare(archives, project, root)
            name, old, new = EDITS[project]
        addition = {**APPEND, ".c": "void Cycle50Probe(void) {}"}[Path(name).suffix]
    target = root / name
    original = target.read_bytes()
    body = original.replace(old.encode(), new.encode(), 1)
    assert body != original
    return target, [body, body + f"\n{addition}\n".encode(), body, original]


def queries(db: sqlite3.Connection) -> list[tuple[str, str, str]]:
    rows = db.execute("SELECT id, name, handle FROM symbols WHERE kind IN ('function','method')")
    return sorted(rows, key=lambda row: hashlib.sha256(row[0].encode()).digest())[:32]


def measure(root: Path, target: Path, edits: list[bytes]) -> dict[str, Any]:
    start = time.perf_counter_ns()
    cpu = time.process_time_ns()
    stats = index_workspace(root, force=True)
    cold_cpu = (time.process_time_ns() - cpu) / 1e6
    cold_wall = (time.perf_counter_ns() - start) / 1e6
    assert not stats.failed_files
    worker = WatchWorker(root)
    with closing(sqlite3.connect(db_file_path(root))) as db:
        pages = db.execute("PRAGMA page_count").fetchone()[0]
        size = pages * db.execute("PRAGMA page_size").fetchone()[0]
        calls = db.execute(
            "SELECT count(*) FROM relations WHERE kind='references' AND "
            "usage_kind IN ('invocation','object-creation') AND resolution IN ('exact','scoped')"
        ).fetchone()[0]
        sample = queries(db)
    assert len(sample) == 32
    replies = []
    for repeat in range(3):
        for key, name, handle in sample:
            start = time.perf_counter_ns()
            orient = orient_workspace(worker.index, OrientRequest((name,)), workspace_root=root)
            middle = time.perf_counter_ns()
            inspect = inspect_symbols(worker.index, InspectRequest((handle,)), workspace_root=root)
            end = time.perf_counter_ns()
            if repeat:
                replies.append(
                    (key, handle, orient, inspect, (middle - start) / 1e6, (end - middle) / 1e6)
                )
    watch = []
    for step in range(3):
        for state, data in zip(("body", "add", "remove", "restore"), edits, strict=True):
            target.write_bytes(data)
            start = time.perf_counter_ns()
            cpu = time.process_time_ns()
            result = worker.apply_batch(
                reindex_paths=[target.relative_to(root).as_posix()], remove_paths=[]
            )
            elapsed = (time.process_time_ns() - cpu) / 1e6
            wall = (time.perf_counter_ns() - start) / 1e6
            assert not result.failed_files and result.indexed_files == 1
            if step:
                watch.append(dict(state=state, cpu=elapsed, wall=wall))
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        1024**2 if sys.platform == "darwin" else 1024
    )
    encode = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    navigation = []
    for key, handle, orient, inspect, first, second in replies:
        found = any(item["h"] == handle for item in json.loads(orient).get("matches", []))
        symbols = json.loads(inspect)["symbols"]
        assert symbols and symbols[0]["h"] == handle
        navigation.append(
            dict(
                key=key,
                found=found,
                orient=first,
                inspect=second,
                tokens=len(encode(orient)) + len(encode(inspect)),
            )
        )
    return dict(
        schema=SCHEMA_VERSION,
        writer=INDEX_WRITER_CONTRACT_VERSION,
        files=stats.total_files,
        symbols=stats.total_symbols,
        calls=calls,
        size=size,
        peak=peak,
        cold_cpu=cold_cpu,
        cold_wall=cold_wall,
        watch=watch,
        navigation=navigation,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", choices=PROJECTS)
    cli.add_argument("archives", type=Path)
    cli.add_argument("vscode", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        os.environ.update(SYNAPSE_DATA_DIR=str(base / "data"), SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        workspace = base / "workspace"
        workspace.mkdir()
        target, edits = sources(args.project, workspace, args.archives, args.vscode)
        print(json.dumps(dict(project=args.project, **measure(workspace, target, edits))))
