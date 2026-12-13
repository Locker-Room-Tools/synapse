"""Diagnose a --diagnostics flow replay and independently score speculative leads."""

import argparse
import json
import os
import random
import sqlite3
from collections import defaultdict, deque
from collections.abc import Iterator
from contextlib import closing
from functools import cache
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from research.navigation.context57 import overload_page, site_excerpt
from research.navigation.flows52 import Graph, Node, Pair, compiler_graph, tasks, verified
from research.navigation.flows53 import CompilerGraph
from research.navigation.leads56 import Evidence, Sites
from research.navigation.orient58 import compare
from synapse.core.index import INDEX_WRITER_CONTRACT_VERSION, SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_file_path


def distances(calls: Sites, start: str) -> dict[str, int]:
    depth = {start: 0}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        for dst in calls.get(node, {}):
            if dst not in depth:
                depth[dst] = depth[node] + 1
                queue.append(dst)
    return depth


def gaps(graph: Graph, calls: Sites, keys: dict[Node, str], start: Node) -> dict[Node, int]:
    """Minimum missing site count over compiler paths up to three hops."""
    cost = {start: 0}
    for _ in range(3):
        best = cost.copy()
        for src, prior in cost.items():
            adjacency = calls.get(keys.get(src, ""), {})
            for dst, lines in graph.get(src, {}).items():
                missing = lines.isdisjoint(adjacency.get(keys.get(dst, ""), set()))
                best[dst] = min(best.get(dst, 4), prior + missing)
        cost = best
    return cost


def supported(
    lead: dict[str, Any], graph: Graph, handles: dict[Node, str], ids: dict[str, Node], pair: Pair
) -> bool:
    nodes = [lead["caller"], lead["candidate"]]
    hops = [dict(file=lead["caller"]["file"], line=lead["site"][0])]
    if lead["from_start"] is not None:
        nodes.insert(0, {"h": handles[pair[0]]})
        hops.insert(0, dict(file=pair[0][0], line=lead["from_start"]["line"]))
    if lead["to_end"] is not None:
        nodes.append({"h": handles[pair[1]]})
        hops.append(dict(file=lead["candidate"]["file"], line=lead["to_end"]["line"]))
    return verified(dict(nodes=nodes, hops=hops), graph, ids, pair)


def load_replay(
    root: Path,
    sites: Path,
    language: str,
    trace: dict[str, Any],
) -> tuple[SymbolIndex, Evidence, Graph, dict[Node, str]]:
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
    index = SymbolIndex(db_file_path(root))
    keys = {}
    for key, row in evidence.nodes.items():
        if row["kind"] not in ("function", "method", "constructor", "property"):
            continue
        node = (row["file_path"], row["start_byte"]) if language == "go" else compiler.identify(row)
        if node is not None:
            if node in keys:
                raise ValueError(f"Duplicate declaration at {node}")
            keys[node] = key
    return index, evidence, graph, keys


def measure(
    root: Path,
    sites: Path,
    language: str,
    trace: dict[str, Any],
    *,
    context: bool = False,
    orient: bool = False,
) -> Iterator[dict[str, Any]]:
    index, evidence, graph, keys = load_replay(root, sites, language, trace)
    if orient:
        yield from compare(root, index, evidence, graph, keys, trace)
        return
    handles = {n: evidence.nodes[k]["handle"] for n, k in keys.items()}
    ids = {v: n for n, v in handles.items()}
    by_name: dict[str, list[Node]] = defaultdict(list)
    for n in sorted(keys):
        by_name[evidence.nodes[keys[n]]["name"]].append(n)
    encode = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary

    @cache
    def retry(path: str, term: str) -> tuple[set[str], int]:
        raw = orient_workspace(index, OrientRequest((term,), path_scope=path), workspace_root=root)
        return {m["h"] for m in json.loads(raw).get("matches", [])}, len(encode(raw))

    @cache
    def compact(path: str, term: str) -> tuple[set[str], int]:
        with index.read_session() as reads:
            raw = overload_page(reads, path, term)
        return {r[0] for r in json.loads(raw)["rows"]}, len(encode(raw))

    @cache
    def reachable(src: str) -> dict[str, int]:
        return distances(evidence.calls, src)

    @cache
    def absent(src: Node) -> dict[Node, int]:
        return gaps(graph, evidence.calls, keys, src)

    pairs = tasks(graph, None)
    destinations = sorted({n for _, n in pairs if n in keys})
    randomizer = random.Random(56)

    @cache
    def controls(src: Node) -> list[Node]:
        return [n for n in destinations if n[0] != src[0] and n not in absent(src)]

    for pair, row in zip(pairs, trace["rows"], strict=True):
        if tuple(map(tuple, row["pair"])) != pair or sum(row["parts"]) != row["tokens"]:
            raise ValueError("Trace does not match compiler tasks or token totals")
        status = row["status"]
        out = dict(
            project=root.name,
            language=language,
            pair=pair,
            reason=status,
            calls=row["calls"],
            tokens=row["tokens"],
        )
        if status == "missing":
            out["reason"] = "orientation" if row.get("hidden") else "declaration"
            out["hidden"] = row.get("hidden")
            if row.get("hidden"):
                out["in_file"] = [
                    evidence.in_file[n[0], evidence.nodes[keys[n]]["name"]]
                    for i, n in enumerate(pair)
                    if i in row["hidden"]
                ]
                if context and row["hidden"] == [0]:
                    caller = evidence.nodes[keys[pair[0]]]
                    name = caller["qualified_name"] or caller["name"]
                    found, cost = retry(caller["file_path"], name)
                    page, page_cost = compact(caller["file_path"], caller["name"])
                    out.update(
                        compact=caller["handle"] in page,
                        compact_tokens=page_cost,
                        qualified=caller["handle"] in found,
                        retry_tokens=cost,
                        prior_retry=row["parts"][1],
                        caller_name=caller["name"],
                    )
                # Counterfactual ceiling only. These handles were not returned to the client.
                reply = json.loads(
                    inspect_symbols(
                        index,
                        InspectRequest(tuple(handles[n] for n in pair), mode="path"),
                        workspace_root=root,
                    )
                )
                out["oracle_found"] = reply["status"] == "found" and verified(
                    reply, graph, ids, pair
                )
        elif status == "not-found":
            coverage = json.loads(row["miss"])["coverage"]
            start, end = (keys[n] for n in pair)
            distance = reachable(start).get(end)
            if distance is None:
                out["reason"] = "disconnected"
            elif distance > coverage["max_hops"]:
                out["reason"] = "too-deep"
            else:
                out["reason"] = "bounded-search"
            out.update(
                limits=coverage["limits_hit"],
                gaps=absent(pair[0])[pair[1]],
                fallback=row["parts"][-1],
                path=row["parts"][-2],
            )
            # Challenge both the broad and unique-name policy outside the known
            # three-hop graph, with same-name and randomly paired destinations.
            alternatives = by_name[evidence.nodes[end]["name"]]
            same = next(
                (n for n in alternatives if n not in absent(pair[0]) and n[0] != pair[0][0]), None
            )
            pool = controls(pair[0])
            for label, other in (
                ("homonym", same),
                ("random", randomizer.choice(pool) if pool else None),
            ):
                if other is not None:
                    decoy = evidence.lead(start, keys[other])
                    out[label] = decoy["same_name"] if decoy else None
            if lead := evidence.lead(start, end):
                cost = len(encode(json.dumps(lead, ensure_ascii=False, separators=(",", ":"))))
                out.update(
                    lead=lead,
                    lead_tokens=cost,
                    supported=supported(lead, graph, handles, ids, pair),
                )
                if context and lead["same_name"] == 1:
                    with index.read_session() as reads:
                        for radius in (0, 1):
                            raw = site_excerpt(reads, root, lead, radius=radius)
                            out[f"excerpt_{radius}"] = len(encode(raw)) if raw else None
        yield out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("language", choices=("go", "rust", "csharp"))
    cli.add_argument("root", type=Path)
    cli.add_argument("sites", type=Path)
    cli.add_argument("trace", type=Path)
    policy = cli.add_mutually_exclusive_group()
    policy.add_argument(
        "--context", action="store_true", help="Measure qualified retries and source-only hints"
    )
    policy.add_argument(
        "--orient", action="store_true", help="Compare file-aware retrieval policies"
    )
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        os.environ.update(SYNAPSE_DATA_DIR=tmp, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        (trace,) = (
            r
            for r in map(json.loads, args.trace.read_text().splitlines())
            if r["project"] == args.root.name
        )
        for row in measure(
            args.root.resolve(),
            args.sites,
            args.language,
            trace,
            context=args.context,
            orient=args.orient,
        ):
            print(json.dumps(row, ensure_ascii=False))
