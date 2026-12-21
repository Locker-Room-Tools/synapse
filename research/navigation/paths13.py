"""Replay frozen cross-file Rust questions on isolated, generation-local graph copies."""

import json
import os
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from research.navigation.cargo09 import capture
from research.navigation.native10 import inputs
from research.navigation.native12 import selected_calls, settings
from research.navigation.rust09 import same, source_tree
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.semantics import Evidence, Snapshot, bind
from synapse.core.workspace import db_path

MEM = ("src/memmem/mod.rs", "src/memmem/searcher.rs")
DIGESTS = {
    "matchit": "4531fa47d5b3ab9e10226c13f74e3268ef4e1555f68006316d26ad497bfb613a",
    "memchr": "8d3a30e9f048f4967a363b655fe4288bab30bfdbad1e07a2ac96aead46be7ed6",
}

type Site = tuple[str, int]
type Pair = tuple[str, str]
type Batch = dict[Site, tuple[Evidence, ...]]


def questions(path: Path, crate: str, symbols: list[sqlite3.Row]) -> list[Pair]:
    with path.open() as stream:
        (sample,) = (
            r for r in map(json.loads, stream) if r["crate"] == crate and r["arm"] == "functions"
        )
    pairs = [
        r["pair"]
        for r in sample["rows"]
        if crate == "matchit" or tuple(x[0] for x in r["pair"]) == MEM
    ]
    assert sha256(json.dumps(pairs).encode()).hexdigest() == DIGESTS[crate]

    def handle(file: str, pos: int) -> str:
        # A nested function can share its enclosing function's range.
        matches = [
            s for s in symbols if s["file_path"] == file and s["start_byte"] <= pos < s["end_byte"]
        ]
        start = max(s["start_byte"] for s in matches)
        (key,) = [s["handle"] for s in matches if s["start_byte"] == start]
        return str(key)

    return [(handle(*a), handle(*b)) for a, b in pairs]


def inventory(
    root: Path, crate: str, sources: dict[str, bytes], *, symbols_only: bool = False
) -> tuple[list[sqlite3.Row], dict[Site, sqlite3.Row], dict[str, dict[int, int]]]:
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        symbols = list(db.execute("SELECT * FROM symbols WHERE kind IN ('function','method')"))
        if symbols_only:
            return symbols, {}, {}
        refs = db.execute("""SELECT r.*, s.start_byte, s.end_byte, s.handle
            FROM relations r JOIN symbols s ON s.id=r.from_symbol_id
            WHERE r.kind='references' AND s.kind IN ('function','method')
            ORDER BY r.from_file_path,r.start_line,r.start_byte_col""")
        sites: dict[Site, sqlite3.Row] = {}
        selected: dict[str, dict[int, int]] = defaultdict(dict)
        for row in refs:
            file = row["from_file_path"]
            if not (file.startswith("src/") if crate == "matchit" else file in MEM):
                continue
            raw = sources[file]
            node = source_tree(raw).root_node.descendant_for_byte_range(
                row["start_byte"], row["end_byte"]
            )
            assert node and node.type == "function_item"
            name = node.child_by_field_name("name")
            assert name
            offset = (
                sum(map(len, raw.splitlines(keepends=True)[: row["start_line"] - 1]))
                + row["start_byte_col"]
                - 1
            )
            assert (file, offset) not in sites
            sites[file, offset] = row
            selected[file][offset] = name.start_point.row + 1
    return symbols, sites, dict(selected)


def decisions(
    root: Path,
    snapshot: Snapshot,
    sites: dict[Site, sqlite3.Row],
    batch: Mapping[Site, tuple[Evidence, ...]],
) -> dict[str, str]:
    if any(
        f.snapshot != snapshot or (f.site.file, f.site.start) != k
        for k, facts in batch.items()
        for f in facts
    ):
        raise ValueError("Mixed generation or misplaced evidence")
    result = {}
    counts: Counter[str] = Counter()
    with SymbolIndex(db_path(root), read_only=True).read_session() as reads:
        for key, row in sites.items():
            facts = batch.get(key, ())
            if len(facts) != 1:
                counts["ambiguous" if facts else "missing"] += 1
                continue
            (fact,) = facts
            bound = bind(reads, fact, snapshot)
            if bound.role == "call" and bound.handle and bound.owner_handle == row["handle"]:
                result[row["id"]] = bound.handle
                counts["call"] += 1
            else:
                counts[bound.gap or bound.role or "unavailable"] += 1
    print(dict(counts), flush=True)
    return result


type Hop = tuple[str, str, str, int, tuple[int, ...]]
type Routes = list[list[Hop]]


def project(db: sqlite3.Connection, edges: dict[str, str]) -> None:
    """Replace all trusted invocations in a disposable copy. No structural bypass."""
    db.execute("UPDATE relations SET resolution='unresolved' WHERE usage_kind='invocation'")
    for rid, handle in edges.items():
        (target, file) = db.execute(
            "SELECT id,file_path FROM symbols WHERE handle=?", (handle,)
        ).fetchone()
        changed = db.execute(
            """UPDATE relations SET to_symbol_id=?,to_file_path=?,resolution='scoped',
            usage_kind='invocation',confidence='medium' WHERE id=? AND kind='references'""",
            (target, file, rid),
        )
        assert changed.rowcount == 1
    db.commit()


def replay(root: Path, pairs: list[Pair], edges: dict[str, str] | None) -> Routes:
    with (
        TemporaryDirectory() as tmp,
        closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as src,
    ):
        path = Path(tmp) / "graph.db"
        with closing(sqlite3.connect(path)) as db:
            src.backup(db)
            if edges is not None:
                project(db, edges)
            index = SymbolIndex(path, read_only=True)
            routes: Routes = []
            for pair in pairs:
                reply = json.loads(
                    inspect_symbols(index, InspectRequest(pair, mode="path"), workspace_root=root)
                )
                assert (
                    reply["status"] in ("found", "not-found")
                    and not reply["coverage"]["exhaustive"]
                )
                if reply["status"] != "found":
                    routes.append([])
                    continue
                nodes = [n["h"] for n in reply["nodes"]]
                assert (nodes[0], nodes[-1]) == pair and 1 <= len(reply["hops"]) <= reply[
                    "coverage"
                ]["max_hops"]
                hops = []
                for a, b, site in zip(nodes[:-1], nodes[1:], reply["hops"], strict=True):
                    file, line = site["file"], site["line"]
                    # The path wire omits columns. Require every eligible column to agree.
                    cols = tuple(
                        r[0]
                        for r in db.execute(
                            """SELECT r.start_byte_col FROM relations r
                        JOIN symbols a ON a.id=r.from_symbol_id
                        JOIN symbols b ON b.id=r.to_symbol_id
                        WHERE a.handle=? AND b.handle=? AND r.from_file_path=? AND r.start_line=?
                        AND r.kind='references' AND r.usage_kind='invocation'
                        AND r.resolution IN ('exact','scoped')
                        ORDER BY r.start_byte_col""",
                            (a, b, file, line),
                        )
                    )
                    assert cols
                    hops.append((a, b, file, line, cols))
                routes.append(hops)
            return routes


def score(
    labels: Path, symbols: list[sqlite3.Row], sources: dict[str, bytes], routes: Routes
) -> dict[str, int]:
    data = json.loads(labels.read_text())
    calls = {tuple(k): c for k, c in data["calls"]}
    ambiguous = {tuple(k) for k in data["ambiguous"]}
    ids = {s["handle"]: s for s in symbols}

    def verified(hop: Hop) -> bool:
        a, b, file, line, cols = hop
        for col in cols:
            key = (file, line, col)
            call = calls.get(key)
            if (
                not call
                or key in ambiguous
                or not same(ids[a], call["caller"], sources)
                or not same(ids[b], call["target"], sources)
            ):
                return False
        return True

    checked = [[verified(h) for h in path] for path in routes]
    return dict(
        verified=sum(bool(c) and all(c) for c in checked),
        unsupported=sum(not all(c) for c in checked),
        missing=checked.count([]),
        hops=sum(map(len, checked)),
        multi=sum(len(c) > 1 for c in checked),
    )


def edit_searcher(root: Path) -> None:
    path = root / MEM[1]
    lines = path.read_bytes().splitlines(keepends=True)
    token = b"do_packed_search(needle)"
    assert lines[134].count(token) == 1
    lines[134] = lines[134].replace(token, b"needle.len() < 32".ljust(len(token)))
    path.write_bytes(b"".join(lines))


def run(folder: Path, binary: Path, history: Path, root: Path, crate: str) -> None:
    version = (
        subprocess.check_output([binary, "--version"], text=True)
        .strip()
        .removeprefix("rust-analyzer ")
    )
    previous: Batch = {}
    baseline: list[Pair] = []
    for stage in ["default", "edited", "windows"] if crate == "memchr" else ["default"]:
        if stage == "edited":
            edit_searcher(root)
        prefix = crate + "." + stage
        assert not index_workspace(root).failed_files
        sources = inputs(root)
        symbols, sites, selected = inventory(root, crate, sources)
        pairs = questions(history, crate, symbols)
        if not baseline:
            baseline = pairs
        assert baseline == pairs
        structural = replay(root, pairs, None)
        mode = "windows" if stage == "windows" else "default"
        snap = Snapshot.capture(
            root,
            sources,
            provider="rust-analyzer",
            version=version,
            build=settings(mode),
            generation=uuid4().hex,
        )
        batch = selected_calls(folder, binary, prefix, snap, sources, Event(), selected)
        assert inputs(root) == sources
        if previous:
            key = next(k for k in previous if previous[k] and batch.get(k))
            try:
                decisions(root, snap, sites, batch | {key: previous[key]})
            except ValueError as exc:
                assert "Mixed generation" in str(exc)
            else:
                raise AssertionError("Previous generation accepted")
        previous = batch
        edges = decisions(root, snap, sites, batch)
        assisted = replay(root, pairs, edges)
        assert inputs(root) == sources and replay(root, pairs, None) == structural
        labels = folder / (prefix + ".labels")
        with patch.dict(os.environ, CARGO_BUILD_TARGET=json.loads(snap.build)["cargo"]["target"]):
            capture(root, labels, False, True)
        assert inputs(root) == sources
        for arm, routes in (("structural", structural), ("provider", assisted)):
            report = score(labels, symbols, sources, routes)
            print(prefix, arm, report, flush=True)
            (folder / f"{prefix}.{arm}.json").write_text(
                json.dumps(list(zip(pairs, routes, strict=True)))
            )
            if arm == "provider":
                assert report["unsupported"] == 0
        if crate == "memchr":
            (packed,) = [
                s["handle"]
                for s in symbols
                if s["file_path"] == MEM[1] and s["name"] == "do_packed_search"
            ]
            ends = [
                r[-1][3] if r else None
                for pair, r in zip(pairs, assisted, strict=True)
                if pair[1] == packed
            ]
            print("do_packed_search", ends, flush=True)
            expected: dict[str, set[int | None]] = {
                "default": {135},
                "edited": {None},
                "windows": {80, 91},
            }
            assert len(ends) == 4 and set(ends) <= expected[stage]
        with TemporaryDirectory() as clean, patch.dict(os.environ, SYNAPSE_DATA_DIR=clean):
            assert not index_workspace(root, force=True).failed_files
            fresh, refs, owners = inventory(root, crate, sources)
            assert questions(history, crate, fresh) == pairs and selected == owners
            assert decisions(root, snap, refs, batch) == edges
            assert (
                replay(root, pairs, None) == structural and replay(root, pairs, edges) == assisted
            )
        print(prefix, "clean parity", flush=True)


if __name__ == "__main__":
    folder, binary, history = (Path(s).resolve() for s in sys.argv[1:4])
    for crate in sys.argv[4:] or ["memchr", "matchit"]:
        (source,) = (folder / "crates").glob(crate + "-[0-9]*")
        with TemporaryDirectory() as temp:
            root = copytree(source, Path(temp).resolve() / source.name)
            run(folder, binary, history, root, crate)
