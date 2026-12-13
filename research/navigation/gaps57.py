"""Find distinct one-edge repairs for the failed cycle 56 path requests."""

import argparse
import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from research.navigation.flows52 import Graph, Node, Pair, compiler_graph, replay, tasks
from research.navigation.flows53 import CompilerGraph
from research.navigation.leads56 import Evidence, Sites
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_file_path


def repairs(
    graph: Graph, calls: Sites, keys: dict[Node, str], questions: list[Pair]
) -> dict[Pair, set[int]]:
    """Allow one absent edge anywhere in up to three compiler hops."""
    by_start: dict[Node, dict[Node, int]] = defaultdict(dict)
    for i, (start, end) in enumerate(questions):
        by_start[start][end] = i
    result: dict[Pair, set[int]] = defaultdict(set)
    for start, targets in by_start.items():
        layer: set[tuple[Node, Pair | None]] = {(start, None)}
        for _ in range(3):
            previous, layer = layer, set()
            for src, gap in previous:
                indexed = calls.get(keys.get(src, ""), {})
                for dst, lines in graph.get(src, {}).items():
                    missing = gap
                    if lines.isdisjoint(indexed.get(keys.get(dst, ""), set())):
                        if gap:
                            continue
                        missing = src, dst
                    layer.add((dst, missing))
                    if dst in targets:
                        if missing is None:
                            raise ValueError("Already reachable")
                        result[missing].add(targets[dst])
    if set().union(*result.values()) != set(range(len(questions))):
        raise ValueError("Missing or repeated question")
    return result


def candidates(db: sqlite3.Connection, root: Path) -> list[tuple[str, str]]:
    """Probe weak C# calls across files under one qualified owner, without compiler labels."""
    methods: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for row in db.execute("SELECT * FROM symbols WHERE kind='method'"):
        methods[row["qualified_name"]].append(row)
    result = []
    for row in db.execute("""
        SELECT r.id, r.to_name, r.start_line, r.start_byte_col, c.file_path, c.qualified_name
        FROM relations r JOIN symbols c ON c.id=r.from_symbol_id
        WHERE r.kind='references' AND r.usage_kind='invocation'
        AND r.resolution NOT IN ('exact','scoped') AND c.kind='method'
    """):
        owner = row["qualified_name"].rsplit(".", 1)[0]
        matches = methods[owner + "." + row["to_name"]]
        if len(matches) != 1 or matches[0]["file_path"] == row["file_path"]:
            continue
        line = (root / row["file_path"]).read_bytes().splitlines()[row["start_line"] - 1]
        if not line[: row["start_byte_col"] - 1].rstrip().endswith((b".", b":")):
            result.append((matches[0]["id"], row["id"]))
    return result


def main() -> None:
    with (
        TemporaryDirectory(dir=os.getenv("SYNAPSE_DATA_DIR")) as work,
        patch.dict(os.environ, SYNAPSE_DATA_DIR=work),
    ):
        measure()


def measure() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("language", choices=("go", "csharp", "rust"))
    cli.add_argument("root", type=Path)
    cli.add_argument("sites", type=Path)
    cli.add_argument("trace", type=Path)
    args = cli.parse_args()
    root = args.root.resolve()
    data = CompilerGraph()
    if args.language == "go":
        data.graph = compiler_graph(args.sites)
    else:
        data.load(root, args.sites, args.language)
    rows = [
        r
        for r in map(json.loads, args.trace.read_text().splitlines())
        if r["project"] == root.name and r["language"] == args.language
    ]
    pairs = tasks(data.graph, None)
    if pairs != [(tuple(a), tuple(b)) for row in rows for a, b in [row["pair"]]]:
        raise ValueError("Mismatched compiler questions")
    questions = [pair for pair, row in zip(pairs, rows, strict=True) if row.get("gaps") == 1]
    stats = index_workspace(root, force=True)
    if stats.failed_files:
        raise ValueError("Incomplete index")
    with closing(sqlite3.connect(db_file_path(root))) as db:
        db.row_factory = sqlite3.Row
        evidence = Evidence(db)
        keys = {}
        for key, row in evidence.nodes.items():
            if row["kind"] not in ("function", "method", "constructor", "property"):
                continue
            node = (
                (row["file_path"], row["start_byte"])
                if args.language == "go"
                else data.identify(row)
            )
            if node is not None:
                if node in keys:
                    raise ValueError("Duplicate declaration")
                keys[node] = key
        edges = repairs(data.graph, evidence.calls, keys, questions)
        updates = candidates(db, root) if args.language == "csharp" else []
        # This is an isolated, disposable replay index.
        db.executemany(
            "UPDATE relations SET to_symbol_id=?,resolution='scoped' WHERE id=?", updates
        )
        db.commit()
        calls = [
            tuple(row)
            for _, key in updates
            for row in db.execute(
                """
                SELECT r.from_file_path, r.start_line, r.start_byte_col,
                       c.start_byte, t.file_path, t.start_byte
                FROM relations r JOIN symbols c ON c.id=r.from_symbol_id
                JOIN symbols t ON t.id=r.to_symbol_id WHERE r.id=?
                """,
                (key,),
            )
        ]
    result: dict[str, Any] = dict(
        project=root.name,
        language=args.language,
        questions=len(questions),
        edges=[
            dict(
                caller=keys.get(a),
                target=keys.get(b),
                lines=sorted(data.graph[a][b]),
                hits=sorted(ids),
            )
            for (a, b), ids in sorted(edges.items())
        ],
    )
    if updates:
        labels = {
            (
                record["file"],
                s["line"],
                s["col"],
                s["caller"]["offset"],
                s["target"]["file"],
                s["target"]["offset"],
            )
            for record in map(json.loads, args.sites.read_text().splitlines())
            for s in record["sites"]
            if s["use"] == "invocation" and s["caller"] and s["target"]
        }
        with patch("research.navigation.flows52.index_workspace", return_value=stats):
            after = replay(root, data.graph, None, identify=data.identify)
        changes: Counter[str] = Counter()
        for before, new in zip(rows, after, strict=True):
            if tuple(map(tuple, before["pair"])) != new["pair"]:
                raise ValueError("Mismatched replay")
            old = before["reason"]
            status = {
                "orientation": "missing",
                "declaration": "missing",
                "disconnected": "not-found",
                "too-deep": "not-found",
            }.get(old, old)
            if status != new["status"]:
                changes[f"{old}/{before.get('gaps')} -> {new['status']}"] += 1
        result.update(
            calls=calls,
            confirmed=sum(call in labels for call in calls),
            replayed=len(rows),
            changes=changes,
            tokens=sum(b["tokens"] - a["tokens"] for a, b in zip(rows, after, strict=True)),
        )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
