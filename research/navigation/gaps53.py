"""Rank single missing compiler edges by the number of short cross-file paths unlocked."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from research.navigation.flows52 import Graph, Node, Pair, compiler_graph, tasks
from research.navigation.flows53 import CompilerGraph


def single_gaps(graph: Graph, trusted: set[Pair]) -> Counter[Pair]:
    """Count each unreachable question once per possible single-edge repair."""
    ends: dict[Node, set[Node]] = defaultdict(set)
    for start, end in tasks(graph, None):
        ends[start].add(end)
    counts: Counter[Pair] = Counter()
    for start, targets in ends.items():
        reached: set[Node] = set()
        candidates: dict[Node, set[Pair]] = defaultdict(set)
        layer: set[tuple[Node, Pair | None]] = {(start, None)}
        for _ in range(3):
            layer = {
                (dest, gap if (src, dest) in trusted else (src, dest))
                for src, gap in layer
                for dest in graph.get(src, {})
                if gap is None or (src, dest) in trusted
            }
            for node, gap in layer:
                if node in targets:
                    if gap is None:
                        reached.add(node)
                    else:
                        candidates[node].add(gap)
        for node in targets - reached:
            counts.update(candidates[node])
    return counts


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("language", choices=("go", "csharp", "rust"))
    cli.add_argument("root", type=Path)
    cli.add_argument("sites", type=Path, help="Compiler comparison JSONL from --sites")
    args = cli.parse_args()
    data = CompilerGraph()
    if args.language == "go":
        data.graph = compiler_graph(args.sites)
    else:
        data.load(args.root, args.sites, args.language)
    trusted: set[Pair] = set()
    for row in map(json.loads, args.sites.read_text().splitlines()):
        if args.language == "rust":
            if row["status"] in {"trusted-hit", "trusted-prefix"}:
                trusted.add((data.rust_node(row["caller"]), data.rust_node(row["target"])))
        elif row["status"] == "call-hit":
            call = row["compiler"]
            if args.language == "go":
                target = call["Target"]
                trusted.add(((row["site"][0], call["Caller"]), (target["File"], target["Offset"])))
            elif call["use"] == "invocation":
                trusted.add((data.roslyn_node(call["caller"]), data.roslyn_node(call["target"])))
    for (a, b), total in sorted(
        single_gaps(data.graph, trusted).items(), key=lambda i: (-i[1], i[0])
    )[:10]:
        print(json.dumps(dict(pairs=total, caller=a, target=b, lines=sorted(data.graph[a][b]))))


if __name__ == "__main__":
    main()
