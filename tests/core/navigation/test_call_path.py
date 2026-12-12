"""Directed call path evidence and explicit search limits."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.models import Relation, ResolutionMethod
from synapse.core.navigation import InspectRequest, inspect_symbols
from tests.core.navigation.builders import add_file, build_index, make_reference, make_symbol

FILE = "path.py"


def edge(a: str, b: str, *, line: int = 2) -> Relation:
    return make_reference(
        f"{a}-{b}-{line}",
        from_symbol_id=a,
        to_symbol_id=b,
        from_file_path=FILE,
        to_file_path=FILE,
        line=line,
    )


def graph(root: Path, edges: list[Relation], *extra: str) -> SymbolIndex:
    index = build_index(root)
    ids = {x for e in edges for x in (e.from_symbol_id, e.to_symbol_id) if x}
    nodes = [make_symbol(x, x, FILE, end_line=3) for x in sorted(ids.union(extra))]
    add_file(index, FILE, nodes, edges)
    return index


def search(index: SymbolIndex, start: str, end: str, budget: int = 2400) -> dict[str, Any]:
    request = InspectRequest((start, end), mode="path", token_budget=budget)
    wire = inspect_symbols(index, request, workspace_root=Path("."))
    assert len(wire) <= budget * 4
    data = json.loads(wire)
    assert isinstance(data, dict)
    assert data["coverage"]["exhaustive"] is False
    return data


def test_directed_shortest_witness_with_cycles_and_mixed_selectors(tmp_path: Path) -> None:
    edges = [edge("a", "b"), edge("b", "a"), edge("b", "c"), edge("c", "d")]
    edges += [edge("a", "e"), replace(edge("e", "d", line=3), resolution=ResolutionMethod.SCOPED)]
    index = graph(tmp_path, edges)
    data = search(index, symbol_handle("a"), "d")
    assert data == search(index, "a", symbol_handle("d"))
    assert data["status"] == "found"
    assert [node["n"] for node in data["nodes"]] == ["a", "e", "d"]
    assert data["hops"] == [
        {"file": FILE, "line": 2, "use": "invocation", "res": "exact", "conf": "high"},
        {"file": FILE, "line": 3, "use": "invocation", "res": "scoped", "conf": "high"},
    ]
    assert search(index, "d", "a")["status"] == "not-found"
    assert search(index, "a", symbol_handle("a"))["status"] == "same-symbol"
    assert search(index, "absent", "d")["missing"] == ["start"]
    assert search(index, "absent", "also_missing")["missing"] == ["start", "end"]


def test_rejects_non_call_or_untrusted_routes(tmp_path: Path) -> None:
    index = graph(
        tmp_path,
        [
            replace(edge("a", "b"), usage_kind="declared-type"),
            replace(edge("a", "c"), resolution=ResolutionMethod.UNIQUE_NAME),
            replace(edge("a", "d"), resolution=None),
            edge("a", "e", line=4),
            replace(edge("a", "f"), from_file_path="elsewhere.py"),
        ],
    )
    for target in "bcdef":
        data = search(index, "a", target)
        assert data["status"] == "not-found"
        assert data["coverage"]["visited"] == 1
        assert "hops" not in data


def test_search_caps_and_empty_branches(tmp_path: Path) -> None:
    edges = [edge(str(i), str(i + 1)) for i in range(6)]
    edges += [edge("many", f"t{i:02}") for i in range(145)]
    index = graph(tmp_path, edges, "missing_path")
    assert search(index, "0", "5")["status"] == "found"
    deep = search(index, "0", "6")
    assert deep["status"] == "not-found"
    assert deep["coverage"]["limits_hit"] == ["depth"]
    wide = search(index, "many", "missing_path")
    assert wide["coverage"]["limits_hit"] == ["fanout", "nodes"]
    assert wide["coverage"]["visited"] <= 64
    with index.read_session() as reads:
        assert len(reads.outgoing_prefix("many", limit=3)) == 3
        with pytest.raises(ValueError):
            reads.outgoing_prefix("many", limit=-1)


def test_over_budget_never_returns_a_partial_chain(tmp_path: Path) -> None:
    huge = "x" * 2500
    data = search(graph(tmp_path, [edge("a", huge)]), "a", huge, 500)
    assert data["status"] == "over-budget"
    assert "nodes" not in data and "hops" not in data
    assert not data["payload_complete"] and not data["budget"]["complete"]


def test_path_requires_two_plain_selectors() -> None:
    for symbols in [("a",), ("a", "b", "c"), ("a", "c_invalid@2")]:
        with pytest.raises(ValueError, match="path"):
            InspectRequest(symbols, mode="path")
    with pytest.raises(ValueError, match="path"):
        InspectRequest(("a", "b"), mode="path", line=1)
    with pytest.raises(ValueError, match="path"):
        InspectRequest(("a", "b"), mode="path", focus="impact")


def test_path_uses_recorded_site_language_without_inferring_calls(tmp_path: Path) -> None:
    index = graph(tmp_path, [edge("a", "b")])
    with index.transaction() as connection:
        connection.execute("UPDATE files SET language = 'unknown' WHERE path = ?", (FILE,))
    assert search(index, "a", "b")["status"] == "not-found"
