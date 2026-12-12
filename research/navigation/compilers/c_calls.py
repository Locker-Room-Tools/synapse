"""Check indexed C invocation endpoints against Clang on trusted local sources."""

import argparse
import hashlib
import json
import sqlite3
import subprocess
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import closing
from itertools import groupby
from pathlib import Path
from typing import Any

from synapse.core.workspace import db_path

Node = dict[str, Any]
Endpoint = tuple[str, int]


def _walk(node: Node) -> Iterator[Node]:
    yield node
    for child in node.get("inner", []):
        yield from _walk(child)


def _offset(loc: Node) -> int | None:
    if "includedFrom" in loc or "expansionLoc" in loc:
        return None
    return loc.get("offset")


def _callee(call: Node) -> Node:
    expr: Node = call["inner"][0]
    while expr["kind"] in {"ImplicitCastExpr", "ParenExpr"}:
        expr = expr["inner"][0]
    target: Node = expr.get("referencedDecl", {})
    return target


def bindings(tree: Node) -> dict[int, list[tuple[Endpoint, Endpoint | None]]]:
    """Key by byte offset. Follow redeclaration IDs, never a spelling match alone."""
    functions = [n for n in tree["inner"] if n.get("kind") == "FunctionDecl"]
    previous = {f["id"]: f["previousDecl"] for f in functions if "previousDecl" in f}

    def canonical(key: str) -> str:
        while key in previous:
            key = previous[key]
        return key

    owners: dict[str, Endpoint] = {}
    bodies: list[tuple[Endpoint, Node]] = []
    for fn in functions:
        # A declaration may start with a type macro such as bool. The name
        # and call expression still need their own ordinary source locations.
        begin = fn["range"]["begin"]
        start = _offset(begin.get("expansionLoc", begin))
        if start is None or _offset(fn["loc"]) is None:
            continue
        for child in fn.get("inner", []):
            if child.get("kind") == "CompoundStmt":
                owner = (fn["name"], start)
                owners[canonical(fn["id"])] = owner
                bodies.append((owner, child))

    calls: dict[int, list[tuple[Endpoint, Endpoint | None]]] = defaultdict(list)
    for caller, body in bodies:
        for node in _walk(body):
            if node.get("kind") != "CallExpr":
                continue
            offset = _offset(node["range"]["begin"])
            if offset is None:
                continue
            decl = _callee(node)
            target = (
                owners.get(canonical(decl["id"])) if decl.get("kind") == "FunctionDecl" else None
            )
            calls[offset].append((caller, target))
    return calls


def audit(root: Path, project: Path, flags: list[str]) -> Counter[str]:
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            "SELECT r.from_file_path,r.start_line,r.start_byte_col,"
            "a.name,a.start_byte,b.name,b.start_byte,a.file_path,b.file_path "
            "FROM relations r JOIN symbols a ON a.id=r.from_symbol_id "
            "JOIN symbols b ON b.id=r.to_symbol_id WHERE r.kind='references' "
            "AND r.usage_kind='invocation' AND r.resolution IN ('scoped','exact') "
            "ORDER BY r.from_file_path,r.start_line,r.start_byte_col"
        ).fetchall()
        digests = dict(db.execute("SELECT path,content_hash FROM files"))
    counts: Counter[str] = Counter()
    for path, sites in groupby(rows, key=lambda row: row[0]):
        if not path.endswith(".c") or not (project / path).resolve().is_relative_to(project):
            raise ValueError(f"Expected a local C translation unit: {path}")
        contents = (project / path).read_bytes()
        if hashlib.sha256(contents).hexdigest() != digests[path]:
            raise ValueError(f"Source differs from index: {path}")
        starts = [0]
        for line in contents.split(b"\n"):
            starts.append(starts[-1] + len(line) + 1)
        result = subprocess.run(
            ["clang", *flags, "-fsyntax-only", "-Xclang", "-ast-dump=json", "--", path],
            cwd=project,
            capture_output=True,
            timeout=60,
            check=False,
        )
        calls = bindings(json.loads(result.stdout)) if not result.returncode else None
        if calls is None:
            print("compile failed", path, result.stderr.decode(errors="replace").splitlines()[:2])
        for _, line_no, col, caller, start, target, dest, src, dst in sites:
            if calls is None:
                counts["compile_failed"] += 1
                continue
            matches = calls.get(starts[line_no - 1] + col - 1, [])
            if len(matches) != 1:
                counts["multiple" if matches else "unjoined"] += 1
            elif src != path or dst != path or matches[0] != ((caller, start), (target, dest)):
                counts["disagreement"] += 1
                print(path, line_no, col, caller, start, target, dest, matches)
            else:
                counts["match"] += 1
    return counts


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("project", type=Path)
    cli.add_argument("flags", nargs=argparse.REMAINDER)
    args = cli.parse_args()
    result = audit(args.root.resolve(), args.project.resolve(), args.flags)
    print(args.project.name, json.dumps(result, sort_keys=True))
    if result["disagreement"] or not result["match"]:
        raise SystemExit(1)
