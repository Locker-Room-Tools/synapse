"""Check the bounded inspection path against a full graph on a pinned workspace."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from research.navigation.paths import Hop, graph, traverse
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, call_path, inspect_symbols
from synapse.core.workspace import db_path


def replay(root: Path, database: Path) -> None:
    with closing(sqlite3.connect(database)) as db:
        edges = graph(db)
    vertices = set(edges).union(hop.callee for group in edges.values() for hop in group)
    if not vertices:
        raise ValueError("Expected indexed src/ Python calls")
    index = SymbolIndex(database)
    counts: Counter[str] = Counter()
    timings: list[float] = []
    for source in sorted(edges):
        targets, _ = traverse(edges, source, len(vertices), len(vertices))
        for end, reference in targets.items():
            if not reference:
                continue
            group = "direct" if len(reference) == 1 else "multi"
            request = InspectRequest((source, end), mode="path")
            start = perf_counter_ns()
            wire = inspect_symbols(index, request, workspace_root=root)
            timings.append((perf_counter_ns() - start) / 1e6)
            data = json.loads(wire)
            coverage = data["coverage"]
            if (
                len(wire) > 9600
                or coverage["exhaustive"]
                or coverage["visited"] > call_path.MAX_NODES
            ):
                raise ValueError("Invalid budget or coverage")
            counts[group] += 1
            if data["status"] != "found":
                counts[data["status"]] += 1
                counts.update(coverage["limits_hit"])
                continue
            nodes = data["nodes"]
            hops = data["hops"]
            if (
                len(nodes) != len(hops) + 1
                or nodes[0]["h"] != source
                or nodes[-1]["h"] != end
                or len(hops) > 5
            ):
                raise ValueError("Invalid chain")
            for caller, callee, site in zip(nodes[:-1], nodes[1:], hops, strict=True):
                witness = Hop(
                    caller["h"],
                    callee["h"],
                    site["file"],
                    site["line"],
                    site["use"],
                    site["res"],
                    site["conf"],
                    caller["n"],
                    callee["n"],
                )
                if not any(witness[:7] == original[:7] for original in edges[caller["h"]]):
                    raise ValueError(f"Unverified hop {witness}")
            counts[group + "_found"] += 1
            counts["witnesses"] += len(hops)
            counts["shortest"] += int(len(hops) == len(reference))
    print(
        json.dumps(
            {
                "counts": counts,
                "median_ms": median(timings),
                "p95_ms": sorted(timings)[int(0.95 * len(timings))],
            }
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--nodes", type=int, default=call_path.MAX_NODES)
    args = parser.parse_args()
    if args.nodes < 2:
        parser.error("A path needs room for both endpoints")
    root = args.workspace.resolve(strict=True)
    with TemporaryDirectory() as temp:
        snapshot = Path(temp) / "snapshot.sqlite"
        with (
            closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as source,
            closing(sqlite3.connect(snapshot)) as backup,
        ):
            source.backup(backup)
        with patch.object(call_path, "MAX_NODES", args.nodes):
            replay(root, snapshot)


if __name__ == "__main__":
    main()
