"""Offline cross-project index, orientation and inspection replay on verified snapshots."""

import argparse
import hashlib
import json
import os
import sqlite3
import tempfile
from collections.abc import Callable
from contextlib import closing
from importlib import import_module
from pathlib import Path
from time import perf_counter
from typing import Any

from research.benchmarks.corpus import SUITES, Project, projects, verify
from research.engine.cycle5 import graph
from research.navigation.polyglot import sites
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.languages import LANGUAGES
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_path


def measure(root: Path, project: Project, tokens: Callable[[str], int]) -> dict[str, Any]:
    available = verify(root, project)
    start = perf_counter()
    stats = index_workspace(root, force=True)
    wall = perf_counter() - start
    if stats.failed_files or stats.languages != [project.language] or not stats.indexed_files:
        raise ValueError(f"{project.repo}: {stats}")
    database = db_path(root)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        records = db.execute(
            "SELECT file_path, start_line, name, kind, handle, "
            "coalesce(qualified_name, name) FROM symbols WHERE kind != 'import'"
        )
        # Sample by source location so owner or handle changes do not reshuffle the panel.
        ordered = sorted(
            records,
            key=lambda row: (
                row[3] not in ("function", "method"),
                hashlib.sha256(repr(row[:4]).encode()).digest(),
                row[4],
            ),
        )
        references = dict(
            db.execute(
                "SELECT resolution, count(*) FROM relations "
                "WHERE kind='references' GROUP BY resolution"
            )
        )
        self_edges = db.execute(
            "SELECT count(*) FROM relations WHERE kind='references' "
            "AND from_symbol_id=to_symbol_id AND resolution IN ('exact','scoped')"
        ).fetchone()[0]
        if (
            db.execute("PRAGMA quick_check").fetchall() != [("ok",)]
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError(f"Corrupt index: {project.repo}")
    index = SymbolIndex(database)
    observations = []
    for path, line, name, kind, handle, qualified in ordered[:16]:
        orient = orient_workspace(index, OrientRequest((name,)), workspace_root=root)
        response = inspect_symbols(index, InspectRequest((handle,)), workspace_root=root)
        matches = json.loads(orient).get("matches", [])
        data = json.loads(response)
        (symbol,) = data["symbols"]
        if symbol["h"] != handle or symbol["n"] != qualified or data["files"][symbol["f"]] != path:
            raise ValueError(f"Handle did not round-trip: {project.repo} {handle}")
        source = symbol.get("src", {}).get("text", "")
        observations.append(
            {
                "key": hashlib.sha256(repr((path, line, name, kind)).encode()).hexdigest(),
                "found": any(row["h"] == handle for row in matches),
                "tokens": tokens(orient) + tokens(response),
                "source_chars": len(source),
                "sites": len(sites(data)),
            }
        )
    if not observations:
        raise ValueError(f"No non-import declarations: {project.repo}")
    return {
        "repo": project.repo,
        "language": project.language,
        "suite": project.suite,
        "revision": project.revision,
        "digest": project.digest,
        "files": stats.indexed_files,
        "ignored": available - stats.indexed_files,
        "symbols": stats.total_symbols,
        "resolution": references,
        "call_kinds": LANGUAGES[project.language].call_usage_kinds,
        "self_edges": self_edges,
        "graph": graph(database),
        "wall_s": round(wall, 4),
        "observations": observations,
    }


def run(directory: Path, suite: str) -> None:
    codec = import_module("tiktoken").get_encoding("o200k_base")
    os.environ["SYNAPSE_NO_IGNORE_BOOTSTRAP"] = "1"
    failures = []
    for project in projects(suite):
        with tempfile.TemporaryDirectory() as temp:
            os.environ["SYNAPSE_DATA_DIR"] = temp
            try:
                result = measure(
                    directory / project.key, project, lambda text: len(codec.encode_ordinary(text))
                )
            except Exception as exc:
                failures.append(project.repo)
                result = {"repo": project.repo, "error": str(exc)}
            print(json.dumps(result, sort_keys=True), flush=True)
    if failures:
        raise SystemExit(f"Failed projects: {', '.join(failures)}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--suite", choices=SUITES, required=True)
    args = cli.parse_args()
    run(args.directory.resolve(strict=True), args.suite)
