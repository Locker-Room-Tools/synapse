"""Measure bounded reachability in a frozen production Python call graph."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict, deque
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

from synapse.core.workspace import db_path

SITES = """
SELECT a.handle, b.handle, r.from_file_path, r.start_line, r.usage_kind,
       r.resolution, r.confidence, a.name, b.name
FROM relations r JOIN symbols a ON a.id=r.from_symbol_id JOIN symbols b ON b.id=r.to_symbol_id
WHERE a.file_path LIKE 'src/%' AND b.file_path LIKE 'src/%' AND a.language='python'
  AND r.kind='references' AND r.usage_kind='invocation' AND r.resolution IN ('exact','scoped')
  AND r.from_file_path=a.file_path AND r.start_line BETWEEN a.start_line AND a.end_line
ORDER BY a.handle, r.resolution, r.start_line, b.handle, r.id
"""


class Hop(NamedTuple):
    caller: str
    callee: str
    file: str
    line: int
    usage: str
    resolution: str
    confidence: str
    source_name: str
    target_name: str


type Graph = dict[str, list[Hop]]
type Paths = dict[str, tuple[Hop, ...]]


def graph(db: sqlite3.Connection) -> Graph:
    edges: Graph = defaultdict(list)
    for row in db.execute(SITES):
        edge = Hop(*row)
        edges[edge.caller].append(edge)
    return edges


def traverse(edges: Graph, start: str, depth: int, nodes: int) -> tuple[Paths, set[str]]:
    """Record the first path per endpoint. Flags describe the whole root search."""
    if depth < 0 or nodes < 1:
        raise ValueError("A search needs nonnegative depth and room for the root")
    seen: Paths = {start: ()}
    queue = deque([start])
    flags: set[str] = set()
    while queue:
        caller = queue.popleft()
        path = seen[caller]
        for edge in edges.get(caller, ()):
            target = edge.callee
            if target in seen:
                if target == start or any(hop.callee == target for hop in path):
                    flags.add("cycle")
            elif len(path) == depth:
                flags.add("depth")
            elif len(seen) >= nodes:
                flags.add("nodes")
            else:
                seen[target] = (*path, edge)
                queue.append(target)
    return seen, flags


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    root = parser.parse_args().workspace.resolve(strict=True)
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        edges = graph(db)
    # Every nonterminal path vertex is a distinct source in this adjacency map.
    total = len(set(edges).union(hop.callee for group in edges.values() for hop in group))
    for depth, nodes in ((total, total), (3, 16), (4, 32), (5, 64)):
        lengths: Counter[int] = Counter()
        flagged: Counter[str] = Counter()
        example: tuple[Hop, ...] = ()
        for source in sorted(edges):
            paths, flags = traverse(edges, source, depth, nodes)
            flagged.update(flags)
            for path in paths.values():
                if path:
                    lengths[len(path)] += 1
                    if len(path) == 4 and not example:
                        example = path
        print(
            json.dumps(
                {
                    "scope": "indexed production Python exact/scoped invocations",
                    "depth": depth,
                    "nodes": nodes,
                    "roots": len(edges),
                    "roots_flagged": flagged,
                    "pairs_by_hops": lengths,
                    "example": [hop._asdict() for hop in example],
                },
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
