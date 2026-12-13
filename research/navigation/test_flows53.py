"""Compiler-only task construction and checks on node identity."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from research.navigation.flows52 import verified
from research.navigation.flows53 import CompilerGraph
from research.navigation.gaps53 import single_gaps


def symbol(path: str, offset: int, end: int, name: str) -> sqlite3.Row:
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        row = db.execute(
            "SELECT ? AS file_path, ? AS start_byte, ? AS end_byte, ? AS name, 'method' AS kind",
            (path, offset, end, name),
        ).fetchone()
        assert isinstance(row, sqlite3.Row)
        return row


def test_rust_uses_compiler_spans_and_rejects_non_prefixes(tmp_path: Path) -> None:
    prefix = b"/// jump\n#[inline]\n"
    (tmp_path / "a.rs").write_bytes(b"x" + prefix + b"fn f(){}")
    d = dict(path="a.rs", offset=len(prefix) + 1, end=len(prefix) + 9, name="f", kind="method")
    file = tmp_path / "sites"
    file.write_text(json.dumps(dict(caller=d, target=d, site=["a.rs", 3, 1], row=None)))
    data = CompilerGraph()
    data.load(tmp_path, file, "rust")
    key = ("a.rs", len(prefix) + 1)
    assert data.graph == {key: {key: {3}}}
    assert data.identify(symbol("a.rs", 1, len(prefix) + 9, "f")) == key
    assert data.identify(symbol("a.rs", 0, len(prefix) + 9, "f")) is None
    assert data.identify(symbol("a.rs", 1, len(prefix) + 8, "f")) is None


def test_roslyn_invocations_only_and_unknown_hop(tmp_path: Path) -> None:
    a = dict(file="a.cs", offset=10, name="A", kind="method")
    b = dict(file="b.cs", offset=20, name="B", kind="method")
    call = dict(caller=a, target=b, use="invocation", line=4)
    sites = tmp_path / "sites"
    sites.write_text(
        json.dumps(
            dict(
                file="a.cs",
                sites=[
                    call,
                    dict(call, line=5, use="object-creation"),
                    dict(call, line=6, target=None),
                ],
            )
        )
    )
    data = CompilerGraph()
    data.load(tmp_path, sites, "csharp")
    start, end = ("a.cs", 10), ("b.cs", 20)
    assert data.graph == {start: {end: {4}}}
    joined = CompilerGraph()
    sites.write_text(
        "\n".join(
            json.dumps(dict(site=["a.cs", 4, 0, "invocation"], compiler=item, status="missing"))
            for item in (call, None)
        )
    )
    joined.load(tmp_path, sites, "csharp")
    assert joined.graph == data.graph
    assert data.identify(symbol("a.cs", 10, 70, "A")) == start
    assert data.identify(symbol("a.cs", 10, 70, "B")) is None
    assert not verified({"nodes": [{"h": "unknown"}]}, data.graph, {}, (start, end))


def test_gap_score_deduplicates_witnesses_and_excludes_reachable_pairs() -> None:
    a, b, c, d, e = ("x", 1), ("x", 2), ("x", 3), ("x", 4), ("y", 5)
    graph = {a: {b: {1}, c: {2}}, b: {d: {3}}, c: {d: {4}}, d: {e: {5, 6}}}
    trusted = {(a, b), (a, c), (b, d), (c, d)}
    assert single_gaps(graph, trusted) == {(d, e): 3}
    graph[b][e] = {7}
    trusted.add((b, e))
    assert single_gaps(graph, trusted) == {(d, e): 1}
