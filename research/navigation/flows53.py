"""Replay compiler-derived invocation paths for one Roslyn project or rustc crate."""

import argparse
import json
import os
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from research.engine.rust50 import Declaration, check_start
from research.navigation.flows52 import Graph, Node, replay, tasks
from synapse.core.index import INDEX_WRITER_CONTRACT_VERSION


class CompilerGraph:
    def __init__(self) -> None:
        self.graph: Graph = {}
        self.csharp: set[tuple[str, int, str, str]] = set()
        self.rust: dict[tuple[str, int, str, str], Declaration] = {}
        self.sources: dict[str, bytes] = {}

    def add(self, caller: Node, target: Node, path: str, line: int) -> None:
        if path != caller[0]:
            raise ValueError("Site outside the caller file")
        self.graph.setdefault(caller, {}).setdefault(target, set()).add(line)

    def roslyn_node(self, decl: dict[str, Any]) -> Node:
        path, offset = decl["file"], decl["offset"]
        self.csharp.add((path, offset, decl["kind"], decl["name"]))
        return path, offset

    def rust_node(self, decl: dict[str, Any]) -> Node:
        d = Declaration(**decl)
        key = (d.path, d.end, d.kind, d.name)
        if self.rust.setdefault(key, d) != d:
            raise ValueError(f"Ambiguous compiler declaration at {key}")
        return d.path, d.offset

    def identify(self, row: sqlite3.Row) -> Node | None:
        path, start, kind, name = row["file_path"], row["start_byte"], row["kind"], row["name"]
        if (path, start, kind, name) in self.csharp:
            return path, start
        d = self.rust.get((path, row["end_byte"], kind, name))
        if d and check_start(d, start, self.sources[path]) != "miss":
            return path, d.offset
        return None

    def load(self, root: Path, sites: Path, language: str) -> None:
        for record in map(json.loads, sites.read_text().splitlines()):
            if language == "csharp":
                if "compiler" in record:
                    path = record["site"][0]
                    calls = [record["compiler"]]
                else:
                    path = record["file"]
                    calls = record["sites"]
                for call in calls:
                    if call and call["use"] == "invocation" and call["caller"] and call["target"]:
                        self.add(
                            self.roslyn_node(call["caller"]),
                            self.roslyn_node(call["target"]),
                            path,
                            call["line"],
                        )
            elif record.get("caller") and record.get("target"):
                self.add(
                    self.rust_node(record["caller"]),
                    self.rust_node(record["target"]),
                    *record["site"][:2],
                )
        for path, *_ in self.rust:
            if path not in self.sources:
                self.sources[path] = (root / path).read_bytes()


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("language", choices=("rust", "csharp"))
    cli.add_argument("root", type=Path)
    cli.add_argument("sites", type=Path)
    cli.add_argument("--all", action="store_true")
    cli.add_argument(
        "--diagnostics",
        action="store_true",
        help="Include per-reply costs, missing handle positions and failed path payloads",
    )
    args = cli.parse_args()
    root = args.root.resolve()
    data = CompilerGraph()
    data.load(root, args.sites, args.language)
    with TemporaryDirectory() as tmp:
        os.environ.update(SYNAPSE_DATA_DIR=tmp, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        rows = replay(
            root,
            data.graph,
            None if args.all else 32,
            identify=data.identify,
            diagnostics=args.diagnostics,
        )
        print(
            json.dumps(
                dict(
                    project=root.name,
                    writer=INDEX_WRITER_CONTRACT_VERSION,
                    eligible=len(tasks(data.graph, None)),
                    rows=rows,
                )
            )
        )


if __name__ == "__main__":
    main()
