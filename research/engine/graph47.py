"""Replay all reachable paths through five hops on the local cycle 45 corpus."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns
from unittest.mock import patch

from research.engine.multi45 import APPEND, EDITS, prepare
from research.navigation.paths import Graph, Hop, traverse
from synapse.core.index import ReadProjections
from synapse.core.indexing import index_workspace
from synapse.core.languages import is_call_usage
from synapse.core.navigation.call_path import MAX_HOPS, MAX_NODES, MAX_ROWS, inspect_call_path
from synapse.core.watch.worker import WatchWorker

type Pair = tuple[str, str]

SITES = """
SELECT a.handle, b.handle, r.from_file_path, r.start_line, r.usage_kind,
       r.resolution, r.confidence, a.name, b.name, f.language
FROM relations r JOIN symbols a ON a.id=r.from_symbol_id JOIN symbols b ON b.id=r.to_symbol_id
JOIN files f ON f.path=r.from_file_path
WHERE r.kind='references' AND r.resolution IN ('exact','scoped')
  AND r.from_file_path=a.file_path AND r.start_line BETWEEN a.start_line AND a.end_line
ORDER BY r.id
"""


def graph(db: sqlite3.Connection) -> Graph:
    edges: Graph = defaultdict(list)
    for row in db.execute(SITES):
        if is_call_usage(row[9], row[4]):
            edges[row[0]].append(Hop(*row[:9]))
    return edges


def distances(edges: Graph) -> dict[Pair, int]:
    vertices = set(edges) | {edge.callee for group in edges.values() for edge in group}
    pairs: dict[Pair, int] = {}
    for start in sorted(edges):
        targets, _ = traverse(edges, start, MAX_HOPS, len(vertices))
        pairs.update({(start, end): len(path) for end, path in targets.items() if path})
    return pairs


def check(
    project: str,
    state: str,
    reads: ReadProjections,
    edges: Graph,
    pairs: dict[Pair, int],
    baseline: dict[Pair, str],
) -> None:
    db = reads.connection
    if graph(db) != edges:
        raise ValueError(f"{project} {state}: trusted graph changed")
    outgoing, incoming = (
        dict(
            db.execute(
                f"SELECT s.handle, count(*) FROM relations r JOIN symbols s "
                f"ON s.id=r.{column} GROUP BY s.handle"
            )
        )
        for column in ("from_symbol_id", "to_symbol_id")
    )
    touched = {
        row[0]
        for row in db.execute("SELECT handle FROM symbols WHERE file_path=?", (EDITS[project][0],))
    }
    counts: Counter[str] = Counter()
    wall: list[int] = []
    cpu: list[int] = []
    for pair, distance in pairs.items():
        start, end = pair
        counts[f"distance_{distance}"] += 1
        counts["edited_endpoint"] += int(start in touched or end in touched)
        counts["wide"] += int(outgoing[start] > MAX_ROWS)
        counts["popular"] += int(incoming[end] > MAX_ROWS)
        counts["both"] += int(outgoing[start] > 1024 and incoming[end] > MAX_ROWS)
        t0, c0 = perf_counter_ns(), process_time_ns()
        wire = inspect_call_path(reads, start, end, 2400)
        cpu.append(process_time_ns() - c0)
        wall.append(perf_counter_ns() - t0)
        data = json.loads(wire)
        coverage = data["coverage"]
        if len(wire) > 9600 or coverage["exhaustive"] or coverage["visited"] > MAX_NODES:
            raise ValueError(f"Bad coverage for {pair}")
        counts.update(coverage["limits_hit"])
        original = baseline.setdefault(pair, wire)
        if original != wire:
            counts["changed"] += 1
            counts["status_changed"] += int(json.loads(original)["status"] != data["status"])
        counts[data["status"]] += 1
        if data["status"] != "found":
            continue
        nodes = [node["h"] for node in data["nodes"]]
        hops = data["hops"]
        if (nodes[0], nodes[-1]) != pair or not distance <= len(hops) <= MAX_HOPS:
            raise ValueError(f"Bad path for {pair}")
        counts["longer"] += int(distance < len(hops))
        for caller, callee, site in zip(nodes[:-1], nodes[1:], hops, strict=True):
            witness = (
                caller,
                callee,
                site["file"],
                site["line"],
                site["use"],
                site["res"],
                site["conf"],
            )
            if not any(witness == edge[:7] for edge in edges[caller]):
                raise ValueError(f"Unverified hop {witness}")
            counts["hops"] += 1
    print(
        json.dumps(
            dict(
                project=project,
                state=state,
                pairs=len(pairs),
                counts=counts,
                max_out=max(outgoing.values()),
                max_in=max(incoming.values()),
                wall_us=[median(wall) / 1000, sorted(wall)[int(len(wall) * 0.95)] / 1000],
                cpu_us=[median(cpu) / 1000, sorted(cpu)[int(len(cpu) * 0.95)] / 1000],
            )
        )
    )


def replay(project: str, root: Path) -> None:
    if index_workspace(root, force=True).failed_files:
        raise ValueError(f"Failed to index {project}")
    worker = WatchWorker(root)
    baseline: dict[Pair, str] = {}
    with worker.index.read_session() as reads:
        edges = graph(reads.connection)
        pairs = distances(edges)
        if not pairs:
            raise ValueError(f"No trusted pairs in {project}")
        check(project, "clean", reads, edges, pairs, baseline)
        with closing(sqlite3.connect(":memory:")) as copy:
            reads.connection.backup(copy)
            copy.row_factory = sqlite3.Row
            copy.execute("UPDATE relations SET rowid=-rowid")
            check(project, "reversed", ReadProjections(copy), edges, pairs, baseline)

    path = EDITS[project][0]
    target = root / path
    original = target.read_bytes()
    addition = f"\n{APPEND[target.suffix]}\n".encode()
    try:
        for state, data in (("append", original + addition), ("restore", original)):
            target.write_bytes(data)
            result = worker.apply_batch(reindex_paths=[path], remove_paths=[])
            if result.failed_files or result.indexed_files != 1:
                raise ValueError(f"Failed to update {project} {state}")
            with worker.index.read_session() as reads:
                check(project, state, reads, edges, pairs, baseline)
    finally:
        target.write_bytes(original)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path)
    parser.add_argument("--project", choices=EDITS, action="append")
    args = parser.parse_args()
    for project in args.project or EDITS:
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "workspace"
            prepare(args.archives, project, root)
            with patch.dict("os.environ", SYNAPSE_DATA_DIR=str(root.parent / "data")):
                replay(project, root)


if __name__ == "__main__":
    main()
