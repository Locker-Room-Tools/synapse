"""Cross-pair failed starts with frozen task destinations to challenge weak-site hints."""

import argparse
import json
import os
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from research.navigation.context57 import site_excerpt
from research.navigation.flows52 import Graph, Node, compiler_graph, tasks
from research.navigation.flows53 import CompilerGraph
from research.navigation.leads56 import Evidence
from research.navigation.misses56 import distances, gaps, supported
from synapse.core.index import INDEX_WRITER_CONTRACT_VERSION, SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_file_path


def policies(lead: dict[str, Any]) -> list[str]:
    """Filter the first proposal without re-ranking it or consulting compiler labels."""
    result = ["broad"]
    if lead["same_name"] == 1:
        result.append("single")
        if lead["to_end"] is not None:
            result.append("suffix")
            if lead["use"] == "invocation":
                result.append("invocation")
                if lead["caller"]["file"] == lead["candidate"]["file"]:
                    result.append("same-file")
    return result


def site_supported(lead: dict[str, Any], graph: Graph, ids: dict[str, Node]) -> bool:
    """Check just the speculative step, independently of any adjacent steps."""
    caller = ids.get(lead["caller"]["h"])
    target = ids.get(lead["candidate"]["h"])
    return (
        caller is not None
        and target is not None
        and lead["site"][0] in graph.get(caller, {}).get(target, set())
    )


def measure(
    root: Path, sites: Path, language: str, trace: dict[str, Any]
) -> Iterator[dict[str, Any]]:
    compiler = CompilerGraph()
    if language == "go":
        compiler.graph = compiler_graph(sites)
    else:
        compiler.load(root, sites, language)
    graph = compiler.graph
    if trace["writer"] != INDEX_WRITER_CONTRACT_VERSION:
        raise ValueError("Replay a matching writer")
    if index_workspace(root, force=True).failed_files:
        raise ValueError("Incomplete index")
    with closing(sqlite3.connect(db_file_path(root))) as db:
        db.row_factory = sqlite3.Row
        evidence = Evidence(db)
    keys: dict[Node, str] = {}
    for key, row in evidence.nodes.items():
        if row["kind"] not in ("function", "method", "constructor", "property"):
            continue
        node = (row["file_path"], row["start_byte"]) if language == "go" else compiler.identify(row)
        if node is not None:
            if node in keys:
                raise ValueError(f"Duplicate declaration at {node}")
            keys[node] = key
    handles = {n: evidence.nodes[k]["handle"] for n, k in keys.items()}
    ids = {v: n for n, v in handles.items()}
    misses: dict[Node, set[Node]] = defaultdict(set)
    destinations: set[Node] = set()
    for pair, row in zip(tasks(graph, None), trace["rows"], strict=True):
        if tuple(map(tuple, row["pair"])) != pair:
            raise ValueError("Trace does not match compiler tasks")
        start, end = pair
        if end in keys:
            destinations.add(end)
        if row["status"] == "not-found":
            misses[start].add(end)

    index = SymbolIndex(db_file_path(root))
    with index.read_session() as reads:
        for start, ends in misses.items():
            known = gaps(graph, evidence.calls, keys, start)
            reachable = distances(evidence.calls, keys[start])
            # Exclude every indexed route, even one beyond the client's hop limit.
            controls = {
                n
                for n in destinations
                if n[0] != start[0] and n not in known and keys[n] not in reachable
            }
            yield dict(project=root.name, start=start, misses=len(ends), controls=len(controls))
            for end in sorted(ends | controls):
                lead = evidence.lead(keys[start], keys[end])
                if not lead:
                    continue
                raw = site_excerpt(reads, root, lead, radius=0)
                yield dict(
                    project=root.name,
                    start=start,
                    end=end,
                    control=end in controls,
                    policies=policies(lead),
                    lead=lead,
                    excerpt=json.loads(raw) if raw else None,
                    site_supported=site_supported(lead, graph, ids),
                    supported=supported(lead, graph, handles, ids, (start, end)),
                )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("language", choices=("go", "rust", "csharp"))
    cli.add_argument("root", type=Path)
    cli.add_argument("sites", type=Path)
    cli.add_argument("trace", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        os.environ.update(SYNAPSE_DATA_DIR=tmp, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        (trace,) = (
            r
            for r in map(json.loads, args.trace.read_text().splitlines())
            if r["project"] == args.root.name
        )
        for row in measure(args.root.resolve(), args.sites, args.language, trace):
            print(json.dumps(row, ensure_ascii=False))
