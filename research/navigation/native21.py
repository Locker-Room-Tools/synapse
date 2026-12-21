"""Replay a frozen Go path corpus with the tag or an explicit offline provider."""

import json
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import closing, contextmanager
from importlib import import_module
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING, Any

import synapse
from research.navigation.flows52 import Graph, Node, Pair, matched_handles
from research.navigation.go21 import LOCK, PROJECTS, Sites, corpus, digest, fingerprint, reachable
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_path

if TYPE_CHECKING:
    from synapse.core.watch import SemanticWorkspace


@contextmanager
def activated(
    root: Path, helper: Path | None, lock: dict[str, Any]
) -> Iterator["SemanticWorkspace | None"]:
    if helper is None:
        yield None
        return
    from synapse.core.semantics import GoProducer
    from synapse.core.watch import SemanticWorkspace

    env = lock["go"]
    selection: dict[str, object] = dict(GOOS=env["GOOS"], GOARCH=env["GOARCH"], Tags=[])
    query = dict(Root=str(root), Build=selection)
    build = subprocess.check_output([helper, "--describe"], input=json.dumps(query), text=True)
    description = json.loads(build)
    assert "Gap" not in description, description
    assert description["Compiler"] == env["GOVERSION"]
    assert all(description[key] == value for key, value in selection.items())
    assert sorted(f for p in description["Packages"].values() for f in p["Files"]) == sorted(
        lock[root.name]["active"]
    )
    data = {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.name in ("go.mod", "go.sum") or p.suffix == ".go"
    }
    host = SemanticWorkspace(
        root,
        provider="go/packages",
        version=env["GOVERSION"],
        inputs=lambda: (build, data),
        produce=GoProducer(helper).export,
    )
    with host.watch(events=False):
        deadline = monotonic() + 45
        while host.current() is None:
            assert not host.error and monotonic() < deadline, host.error
            sleep(0.02)
        batch = host.calls()
        assert batch and batch.selected_files == frozenset(lock[root.name]["active"])
        yield host
    assert host.current() is None


def audit(
    reply: dict[str, Any],
    pair: Pair,
    ids: dict[str, Node],
    truth: Sites,
    stored: Sites,
    provider: bool,
) -> list[bool]:
    nodes = [ids.get(n["h"]) for n in reply["nodes"]]
    assert len(nodes) >= 2 and len(nodes) == len(reply["hops"]) + 1
    assert (nodes[0], nodes[-1]) == pair
    valid = []
    for a, b, hop in zip(nodes[:-1], nodes[1:], reply["hops"], strict=True):
        if a is None or b is None or a[0] != hop["file"] or hop["use"] != "invocation":
            valid.append(False)
            continue
        # The release omits columns. Require every matching indexed site to be supported.
        sites = {site for site in stored.get((a, b), set()) if site[0] == hop["line"]}
        if provider:
            assert hop["res"] == "backend"
            sites &= {(hop["line"], hop["column"])}
        else:
            assert hop["res"] in ("exact", "scoped")
        valid.append(bool(sites) and sites <= truth.get((a, b), set()))
    return valid


def graph(sites: Sites) -> Graph:
    result: Graph = {}
    for (a, b), positions in sites.items():
        result.setdefault(a, {})[b] = {line for line, _ in positions}
    return result


def replay(
    root: Path, index: SymbolIndex, labels: bytes, host: "SemanticWorkspace | None"
) -> dict[str, Any]:
    truth, cases = corpus(labels)
    encode = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary

    def cost(raw: str) -> int:
        return len(encode(raw))

    stored: Sites = defaultdict(set)
    reported: Sites = defaultdict(set)
    gaps: Counter[str] = Counter()
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        records = db.execute("""SELECT file_path,start_byte,end_byte,name,handle FROM symbols
            WHERE kind IN ('function','method')""").fetchall()
        symbols = {(f, start): (name, h) for f, start, _, name, h in records}
        assert len(records) == len(symbols)
        ids = {h: k for k, (_, h) in symbols.items()}
        if host is None:
            edges = db.execute("""SELECT a.handle,b.handle,r.start_line,r.start_byte_col
                FROM relations r JOIN symbols a ON a.id=r.from_symbol_id
                JOIN symbols b ON b.id=r.to_symbol_id WHERE r.kind='references'
                AND r.usage_kind='invocation' AND r.resolution IN ('exact','scoped')
                AND r.from_file_path=a.file_path
                AND r.start_line BETWEEN a.start_line AND a.end_line""")
            for a, b, line, col in edges:
                if a in ids and b in ids:
                    stored[ids[a], ids[b]].add((line, col))

    if host is not None:
        from synapse.core.semantics import Location, bind

        def enclosing(loc: Location) -> Node | None:
            nodes = [(f, s) for f, s, e, _, _ in records if f == loc.file and s <= loc.start < e]
            return nodes[0] if len(nodes) == 1 else None

        calls = host.calls()
        assert calls
        with index.read_session() as reads:
            for _, fact in calls.outgoing:
                assert fact.owner
                src, dst = enclosing(fact.owner), enclosing(fact.targets[0])
                raw = (root / fact.site.file).read_bytes()[: fact.site.start]
                pos = (raw.count(b"\n") + 1, len(raw) - raw.rfind(b"\n"))
                if src and dst:
                    reported[src, dst].add(pos)
                binding = bind(reads, fact, calls.snapshot)
                edge = binding.call_site
                if edge is None:
                    gaps[binding.gap or "unindexed-site"] += 1
                else:
                    assert (
                        src
                        and dst
                        and binding.owner_handle == symbols[src][1]
                        and binding.handle == symbols[dst][1]
                    )
                    assert (edge.start_line, edge.start_byte_col) == pos
                    stored[src, dst].add(pos)
    available = graph(stored)
    before_binding = graph(reported)
    reference = graph(truth)
    rows = []
    for kind, pair in cases:
        row: dict[str, Any] = dict(kind=kind, pair=pair, stage="declaration", orient=[])
        rows.append(row)
        if any(n not in symbols for n in pair):
            continue
        handles = tuple(symbols[n][1] for n in pair)
        names = tuple(symbols[n][0] for n in pair)
        raw_page = orient_workspace(index, OrientRequest(names), workspace_root=root)
        row["orient"].append(cost(raw_page))
        shown = matched_handles(raw_page)
        for n in pair:
            name, h = symbols[n]
            if h not in shown:
                page = orient_workspace(
                    index, OrientRequest((name,), path_scope=n[0]), workspace_root=root
                )
                shown.update(matched_handles(page))
                row["orient"].append(cost(page))
        hidden = not shown.issuperset(handles)
        # A hidden pair gets a separate known-handle diagnostic, excluded from workflow costs.
        request = InspectRequest(handles, mode="path")
        if host is None:
            wire = inspect_symbols(index, request, workspace_root=root)
        else:
            from synapse.core.navigation import inspect_backend_path

            wire = inspect_backend_path(index, request, workspace_root=root, workspace=host)
            snapshot = host.current()
            assert snapshot and json.loads(wire)["coverage"]["generation"] == snapshot.generation
            wire = wire.replace(snapshot.generation, digest(labels)[:32])
        reply = json.loads(wire)
        row["path"] = cost(wire)
        assert reply["status"] in ("found", "not-found"), reply
        if reply["status"] == "found":
            hits = audit(reply, pair, ids, truth, stored, host is not None)
            row["hops"] = len(hits)
            row["bad"] = hits.count(False)
            result = "verified" if all(hits) else "unsupported"
            if not all(hits) or kind != "positive":
                row["unexpected"] = reply
        elif kind != "positive":
            result = "rejected"
        else:
            start, end = pair
            if end in reachable(available, start):
                result = "traversal"
            elif host and end in reachable(before_binding, start):
                result = "binding"
            else:
                result = "coverage"
            if not hidden:
                for mode in ("default", "compact"):
                    fallback = inspect_symbols(
                        index, InspectRequest(handles, mode=mode), workspace_root=root
                    )
                    row[mode] = cost(fallback)
                    shown_lines: dict[Node, range] = {}
                    for item in json.loads(fallback).get("symbols", []):
                        if src := item.get("src"):
                            node = ids[item["h"]]
                            lo, hi = src["lines"]
                            lines = (root / node[0]).read_text().split("\n")
                            assert src["text"] == "\n".join(lines[lo - 1 : hi])
                            shown_lines[node] = range(lo, hi + 1)
                    row[mode + "_both"] = set(shown_lines) == set(pair)
                    row[mode + "_first"] = any(
                        lines.intersection(shown_lines.get(start, range(0)))
                        and end in reachable(reference, next_node)
                        for next_node, lines in reference[start].items()
                    )
        row.update(known=result, stage="retrieval" if hidden else result)
    expected = {(a, b, p) for (a, b), positions in truth.items() for p in positions}
    indexed = {(a, b, p) for (a, b), positions in stored.items() for p in positions}
    return dict(
        rows=rows,
        truth=len(expected),
        bound=len(indexed),
        matched=len(expected & indexed),
        gaps=dict(gaps),
        reported=sum(map(len, reported.values())),
    )


def run(folder: Path, arm: str) -> None:
    assert arm in ("tag", "provider")
    source = (folder / "tag" if arm == "tag" else Path.cwd()) / "src"
    assert Path(synapse.__file__).resolve().is_relative_to(source)
    lock = json.loads(LOCK.read_text())
    for name, pin in PROJECTS.items():
        root = folder / "roots" / name
        labels = (folder / f"{name}.labels").read_bytes()
        assert dict(pin=pin, **fingerprint(root, labels)) == lock[name]
        assert not index_workspace(root, force=True).failed_files
        index = SymbolIndex(db_path(root), read_only=True)
        with activated(root, folder / "go-evidence" if arm == "provider" else None, lock) as host:
            result = replay(root, index, labels, host)
        assert dict(pin=pin, **fingerprint(root, labels)) == lock[name]
        rows = result["rows"]
        print(
            name,
            arm,
            {k: v for k, v in result.items() if k != "rows"},
            Counter(r["stage"] for r in rows),
            flush=True,
        )
        (folder / f"{name}.{arm}.json").write_text(json.dumps(result, sort_keys=True) + "\n")


def summary(folder: Path) -> None:
    lock = json.loads(LOCK.read_bytes())
    for arm in ("tag", "provider"):
        rows = []
        for name in PROJECTS:
            result = json.loads((folder / f"{name}.{arm}.json").read_bytes())
            labels = (folder / f"{name}.labels").read_bytes()
            assert (
                dict(pin=PROJECTS[name], **fingerprint(folder / "roots" / name, labels))
                == lock[name]
            )
            _, cases = corpus(labels)
            assert [(r["kind"], tuple(map(tuple, r["pair"]))) for r in result["rows"]] == cases
            rows.extend(result["rows"])
        print(
            arm,
            "controls",
            Counter((r["kind"], r["stage"]) for r in rows if r["kind"] != "positive"),
        )
        positive = [r for r in rows if r["kind"] == "positive"]
        for scope, group in [
            ("all", positive),
            (
                "outside examples",
                [r for r in positive if not r["pair"][0][0].startswith("examples/")],
            ),
        ]:
            print(scope, Counter((r["stage"], r.get("known")) for r in group))
            print(
                "hops",
                Counter(r.get("hops") for r in group),
                "bad",
                sum(r.get("bad", 0) for r in group),
            )
            paths = [r for r in group if r["stage"] not in ("retrieval", "declaration")]
            orient = sum(sum(r["orient"]) for r in group)
            path = sum(r["path"] for r in paths)
            calls = sum(len(r["orient"]) for r in group) + len(paths)
            print("orient, path, total, calls", orient, path, orient + path, calls)
            for mode in ("default", "compact"):
                misses = [r for r in paths if mode in r]
                fallback = sum(r[mode] for r in misses)
                print(
                    mode,
                    len(misses),
                    fallback,
                    orient + path + fallback,
                    calls + len(misses),
                    Counter((r[mode + "_both"], r[mode + "_first"]) for r in misses),
                )


if __name__ == "__main__":
    folder = Path(sys.argv[1]).resolve()
    if sys.argv[2] == "summary":
        summary(folder)
    else:
        run(folder, sys.argv[2])
