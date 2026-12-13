"""Rebuild private fallback fixtures from the cycle 56 and 58 traces."""

import argparse
import json
import os
from collections.abc import Iterator
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from research.navigation.context57 import site_excerpt
from research.navigation.flows52 import Graph, Pair, tasks
from research.navigation.misses56 import load_replay
from synapse.core.navigation import InspectRequest, inspect_symbols


def routes(graph: Graph, pair: Pair) -> Iterator[list[list[tuple[str, int]]]]:
    """Physical call lines on each simple two- or three-hop compiler route."""
    start, end = pair
    for via, lines in graph[start].items():
        if via in pair:
            continue
        first = [(start[0], n) for n in sorted(lines)]
        for node, second in graph.get(via, {}).items():
            hop = [(via[0], n) for n in sorted(second)]
            if node == end:
                yield [first, hop]
            elif node not in (start, via) and end in graph.get(node, {}):
                yield [first, hop, [(node[0], n) for n in sorted(graph[node][end])]]


def capture(
    root: Path,
    sites: Path,
    language: str,
    trace: dict[str, Any],
    orientations: Iterator[dict[str, Any]],
) -> Iterator[dict[str, Any]]:
    index, evidence, graph, keys = load_replay(root, sites, language, trace)
    encode = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    for pair, row in zip(tasks(graph, None), trace["rows"], strict=True):
        if tuple(map(tuple, row["pair"])) != pair:
            raise ValueError("Unordered baseline")
        if not row["calls"]:
            continue
        orientation = next(orientations)
        arms = orientation["arms"]
        original = arms["original"]
        if row["pair"] != orientation["pair"] or any(
            row[k] != original[k] for k in ("tokens", "calls", "status")
        ):
            raise ValueError("Mismatched orientation")
        if not any(arms[k]["status"] == "not-found" for k in ("original", "names_scoped", "files")):
            continue
        start, end = (keys[n] for n in pair)
        handles = tuple(evidence.nodes[n]["handle"] for n in (start, end))
        raw = inspect_symbols(index, InspectRequest(handles), workspace_root=root)
        cost = len(encode(raw))
        miss = row.get("miss") or inspect_symbols(
            index, InspectRequest(handles, mode="path"), workspace_root=root
        )
        if json.loads(miss)["status"] != "not-found":
            raise ValueError("Expected a path miss")
        for arm in ("original", "names_scoped", "files"):
            data = arms[arm]
            if (
                data["status"] == "not-found"
                and data["orient"] + len(encode(miss)) + cost != data["tokens"]
            ):
                raise ValueError("Fallback costs changed")
        lead = evidence.lead(start, end)
        hint = None
        if lead and lead["same_name"] == 1:
            with index.read_session() as reads:
                hint = site_excerpt(reads, root, lead, radius=1)
        paths = list(routes(graph, pair))
        assert paths
        yield dict(project=root.name, pair=pair, handles=handles, full=raw, hint=hint, routes=paths)
    if next(orientations, None) is not None:
        raise ValueError("Extra orientation rows")


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("language", choices=("go", "rust", "csharp"))
    for name in ("root", "sites", "trace", "orient"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as tmp, args.orient.open() as stream:
        os.environ.update(SYNAPSE_DATA_DIR=tmp, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        (trace,) = (
            r
            for r in map(json.loads, args.trace.read_text().splitlines())
            if r["project"] == args.root.name
        )
        rows = (r for r in map(json.loads, stream) if r["project"] == args.root.name)
        for record in capture(args.root.resolve(), args.sites, args.language, trace, rows):
            print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
