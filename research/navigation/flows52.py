"""Replay compiler-derived Go flow questions through the public navigation projections."""

import argparse
import hashlib
import json
import os
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from contextlib import closing
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from synapse.core.index import INDEX_WRITER_CONTRACT_VERSION, SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_file_path

type Node = tuple[str, int]
type Pair = tuple[Node, Node]
type Graph = dict[Node, dict[Node, set[int]]]


def compiler_graph(path: Path) -> Graph:
    graph: Graph = {}
    for line in path.read_text().splitlines():
        item = json.loads(line)
        call = item["compiler"]
        if not call or call["Caller"] < 0 or not (target := call["Target"]):
            continue
        caller = item["site"][0], call["Caller"]
        callee = target["File"], target["Offset"]
        graph.setdefault(caller, {}).setdefault(callee, set()).add(call["Line"])
    return graph


def tasks(graph: Graph, limit: int | None = 32) -> list[Pair]:
    """Sample by caller before taking a second question on the same declaration."""
    by_caller: dict[Node, list[Pair]] = defaultdict(list)
    for start, direct in graph.items():
        seen = {start, *direct}
        frontier = set(direct)
        for _ in range(2):
            frontier = {target for node in frontier for target in graph.get(node, {})} - seen
            seen.update(frontier)
            by_caller[start].extend((start, end) for end in frontier if start[0] != end[0])

    def key(pair: Pair) -> bytes:
        return hashlib.sha256(repr(pair).encode()).digest()

    ranked = [
        (i, key(pair), pair)
        for group in by_caller.values()
        for i, pair in enumerate(sorted(group, key=key))
    ]
    return [pair for _, _, pair in sorted(ranked)[:limit]]


def verified(reply: dict[str, Any], graph: Graph, ids: dict[str, Node], pair: Pair) -> bool:
    if any(n["h"] not in ids for n in reply["nodes"]):
        return False
    nodes = [ids[n["h"]] for n in reply["nodes"]]
    return (
        len(nodes) >= 2
        and (nodes[0], nodes[-1]) == pair
        and len(reply["hops"]) == len(nodes) - 1
        and all(
            site["file"] == caller[0] and site["line"] in graph.get(caller, {}).get(callee, set())
            for caller, callee, site in zip(nodes[:-1], nodes[1:], reply["hops"], strict=True)
        )
    )


def matched_handles(raw: str) -> set[str]:
    page = json.loads(raw)
    column = page.get("match_fields", ["h"]).index("h")
    return {m[column] if isinstance(m, list) else m["h"] for m in page.get("matches", [])}


def replay(
    root: Path,
    graph: Graph,
    limit: int | None,
    *,
    diagnostics: bool = False,
    identify: Callable[[sqlite3.Row], Node | None] | None = None,
) -> list[dict[str, Any]]:
    assert not index_workspace(root, force=True).failed_files
    index = SymbolIndex(db_file_path(root))
    with closing(sqlite3.connect(db_file_path(root))) as db:
        db.row_factory = sqlite3.Row
        symbols: dict[Node, tuple[str, str]] = {}
        for row in db.execute(
            "SELECT file_path,start_byte,end_byte,name,kind,handle FROM symbols "
            "WHERE kind IN ('function','method','constructor','property')"
        ):
            key = identify(row) if identify else (row["file_path"], row["start_byte"])
            if key is not None:
                if key in symbols:
                    raise ValueError(f"Duplicate declaration at {key}")
                symbols[key] = row["name"], row["handle"]
    ids = {h: key for key, (_, h) in symbols.items()}
    encode = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    rows = []
    for pair in tasks(graph, limit):
        replies: list[str] = []
        status = "missing"
        details: dict[str, Any] = {}
        if all(n in symbols for n in pair):
            names = tuple(symbols[n][0] for n in pair)
            handles = tuple(symbols[n][1] for n in pair)
            replies.append(orient_workspace(index, OrientRequest(names), workspace_root=root))
            shown = matched_handles(replies[-1])
            for n in pair:
                name, handle = symbols[n]
                if handle not in shown:
                    replies.append(
                        orient_workspace(
                            index, OrientRequest((name,), path_scope=n[0]), workspace_root=root
                        )
                    )
                    shown.update(matched_handles(replies[-1]))
            if diagnostics:
                details["hidden"] = [i for i, h in enumerate(handles) if h not in shown]
            if shown.issuperset(handles):
                replies.append(
                    inspect_symbols(
                        index, InspectRequest(handles, mode="path"), workspace_root=root
                    )
                )
                reply = json.loads(replies[-1])
                status = reply["status"]
                if status == "found":
                    if not verified(reply, graph, ids, pair):
                        status = "unverified"
                else:
                    if diagnostics:
                        details["miss"] = replies[-1]
                    replies.append(
                        inspect_symbols(index, InspectRequest(handles), workspace_root=root)
                    )
        costs = [len(encode(r)) for r in replies]
        if diagnostics:
            details["parts"] = costs
        rows.append(
            dict(
                pair=pair,
                status=status,
                calls=len(replies),
                tokens=sum(costs),
                **details,
            )
        )
    return rows


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("roots", type=Path)
    cli.add_argument("sites", type=Path)
    cli.add_argument("--all", action="store_true", help="Run all eligible endpoint pairs")
    cli.add_argument(
        "--diagnostics",
        action="store_true",
        help="Include per-reply costs, missing handle positions and failed path payloads",
    )
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        os.environ.update(SYNAPSE_DATA_DIR=tmp, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        for project in ("go-chi_chi", "spf13_cobra", "pflag"):
            graph = compiler_graph(args.sites / f"{project}.sites")
            rows = replay(
                (args.roots / project).resolve(),
                graph,
                None if args.all else 32,
                diagnostics=args.diagnostics,
            )
            print(
                json.dumps(dict(project=project, writer=INDEX_WRITER_CONTRACT_VERSION, rows=rows)),
                flush=True,
            )


if __name__ == "__main__":
    main()
