"""Directed call path evidence and explicit search limits."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.models import Relation, ResolutionMethod
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_path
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


def search(
    index: SymbolIndex, start: str, end: str, budget: int = 2400, *, via: str | None = None
) -> dict[str, Any]:
    symbols = (start, end) if via is None else (start, via, end)
    request = InspectRequest(symbols, mode="path", token_budget=budget)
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


def test_finds_narrow_incoming_path_across_wide_outgoing_frontier(tmp_path: Path) -> None:
    forks = [f"fork{i:02}" for i in range(40)]
    edges = [edge("start", fork) for fork in forks]
    edges += [edge(fork, f"{fork}_leaf") for fork in forks]
    edges += [
        edge("start", "bridge", line=3),
        replace(edge("bridge", "caller"), resolution=ResolutionMethod.SCOPED),
        edge("caller", "end", line=3),
        edge("end", "fork00"),
    ]
    index = graph(tmp_path, edges)

    data = search(index, "start", "end")
    assert data == search(index, symbol_handle("start"), symbol_handle("end"))
    assert data["status"] == "found"
    assert [node["n"] for node in data["nodes"]] == ["start", "bridge", "caller", "end"]
    assert [(hop["line"], hop["res"]) for hop in data["hops"]] == [
        (3, "exact"),
        (2, "scoped"),
        (3, "exact"),
    ]
    assert data["coverage"]["visited"] <= 64


def test_reverse_search_omits_oversized_witness(tmp_path: Path) -> None:
    name = "x" * 2500
    index = graph(tmp_path, [edge("start", name), edge("start", "unused"), edge(name, "end")])
    small = search(index, "start", "end", budget=500)
    assert small["status"] == "over-budget"
    assert "nodes" not in small and "hops" not in small


@pytest.mark.parametrize(
    "defect", ["unknown-language", "wrong-file", "no-line", "out-of-span", "neutral", "heuristic"]
)
def test_reverse_search_requires_call_site_evidence(tmp_path: Path, defect: str) -> None:
    caller_file = "caller.py"
    index = build_index(tmp_path)
    add_file(
        index,
        FILE,
        [make_symbol(node, node, FILE, end_line=3) for node in ("start", "dead_end", "end")],
        [
            edge("start", "dead_end"),
            replace(edge("start", "caller"), to_file_path=caller_file),
        ],
    )
    site = replace(edge("caller", "end"), from_file_path=caller_file)
    if defect == "wrong-file":
        site = replace(site, from_file_path=FILE)
    elif defect == "no-line":
        site = replace(site, start_line=None)
    elif defect == "out-of-span":
        site = replace(site, start_line=4)
    elif defect == "neutral":
        site = replace(site, usage_kind="declared-type")
    elif defect == "heuristic":
        site = replace(site, resolution=ResolutionMethod.UNIQUE_NAME)
    add_file(index, caller_file, [make_symbol("caller", "caller", caller_file, end_line=3)], [site])
    if defect == "unknown-language":
        with index.transaction() as connection:
            connection.execute(
                "UPDATE files SET language = 'unknown' WHERE path = ?", (caller_file,)
            )

    data = search(index, "start", "end")
    assert data["status"] == "not-found"
    assert "hops" not in data


def test_reverse_search_does_not_reverse_an_outgoing_call(tmp_path: Path) -> None:
    index = graph(
        tmp_path,
        [edge("start", "bridge"), edge("start", "dead_end"), edge("end", "bridge")],
    )

    data = search(index, "start", "end")
    assert data["status"] == "not-found"
    assert "hops" not in data


def test_incoming_prefix_filters_before_limit_and_preserves_order(tmp_path: Path) -> None:
    incoming = [edge("z", "end"), edge("a", "end"), edge("m", "end")]
    index = graph(tmp_path, [edge("end", "z"), incoming[0], edge("a", "other"), *incoming[1:]])

    with index.read_session() as reads:
        assert [row.id for row in reads.incoming_prefix("end", limit=2)] == [
            row.id for row in incoming[:2]
        ]
        assert reads.incoming_prefix("absent", limit=1) == []
        with pytest.raises(ValueError):
            reads.incoming_prefix("end", limit=0)


def test_call_path_reports_incoming_truncation(tmp_path: Path) -> None:
    incoming = [
        replace(edge(f"noise{i:03}", "end"), usage_kind="declared-type") for i in range(128)
    ]
    index = graph(
        tmp_path,
        [edge("start", "caller"), edge("start", "dead_end"), *incoming, edge("caller", "end")],
    )

    data = search(index, "start", "end")
    assert data["status"] == "found"
    assert "fanin" in data["coverage"]["limits_hit"]
    assert data["coverage"]["visited"] <= 64


def test_wide_path_is_independent_of_incoming_and_outgoing_write_order(tmp_path: Path) -> None:
    incoming = [edge(f"noise{i:03}", "end") for i in range(128)]
    outgoing = [edge("caller", f"noise{i:03}") for i in range(128)]
    root = [edge("start", "caller"), edge("start", "unused")]
    join = edge("caller", "end", line=3)

    first = graph(tmp_path / "first", [*root, join, *incoming, *outgoing])
    last = graph(tmp_path / "last", [*root, *incoming, *outgoing, join])
    data = search(first, "start", "end")
    assert data == search(last, "start", "end")
    assert [node["n"] for node in data["nodes"]] == ["start", "caller", "end"]
    assert data["coverage"]["limits_hit"] == ["fanin", "fanout"]


def test_capped_reverse_list_cannot_choose_between_two_callers(tmp_path: Path) -> None:
    root = [edge("start", "a"), edge("start", "b")]
    noise = [edge(f"noise{i:03}", "end") for i in range(127)]
    a, b = edge("a", "end"), edge("b", "end")
    first = graph(tmp_path / "first", [*root, a, *noise, b])
    last = graph(tmp_path / "last", [*root, b, *noise, a])
    data = search(first, "start", "end")
    assert data == search(last, "start", "end")
    assert data["coverage"]["limits_hit"] == ["fanin"]
    assert [node["n"] for node in data["nodes"]] == ["start", "a", "end"]


def test_outgoing_scan_ceiling_allows_one_last_reverse_join(tmp_path: Path) -> None:
    other = [edge("start", f"noise{i:04}") for i in range(1023)]
    direct = edge("start", "end", line=3)
    fits = graph(tmp_path / "fits", [*other, direct])
    large = graph(tmp_path / "large", [direct, *other, edge("start", "extra")])
    for index in (fits, large):
        data = search(index, "start", "end")
        assert data["status"] == "found"
        assert data["coverage"]["visited"] == 2
        assert data["coverage"]["max_outgoing_scan"] == 1024
        assert data["coverage"]["limits_hit"] == ["fanout"]

    incoming = [edge(f"other{i}", "end") for i in range(128)]
    both = graph(tmp_path / "both", [direct, *other, edge("start", "extra"), *incoming])
    miss = search(both, "start", "end")
    assert miss["status"] == "not-found"
    assert miss["coverage"]["limits_hit"] == ["fanin", "fanout"]
    assert miss["coverage"]["visited"] == 2


def test_many_callers_leave_room_to_expand_the_forward_chain(tmp_path: Path) -> None:
    incoming = [edge(f"noise{i:03}", "end") for i in range(60)]
    path = [
        edge("start", "bridge"),
        edge("bridge", "next"),
        edge("next", "caller"),
        edge("caller", "end"),
    ]
    index = graph(tmp_path, [*incoming, *path, edge("start", "unused")])
    data = search(index, "start", "end")
    assert [node["n"] for node in data["nodes"]] == ["start", "bridge", "next", "caller", "end"]
    assert data["coverage"]["limits_hit"] == ["fanin"]
    assert data["coverage"]["visited"] <= 6


def test_reverse_search_checks_later_sites_for_the_same_caller(tmp_path: Path) -> None:
    index = graph(
        tmp_path,
        [
            edge("start", "bridge"),
            edge("start", "unused"),
            replace(edge("bridge", "end", line=1), from_file_path="wrong.py"),
            edge("bridge", "end", line=3),
        ],
    )
    data = search(index, "start", "end")
    assert [site["line"] for site in data["hops"]] == [2, 3]


def test_wide_second_caller_set_discards_entire_reverse_layer(tmp_path: Path) -> None:
    edges = [
        edge("end_a", "end"),
        edge("end_b", "end"),
        edge("leaf00", "next"),
        edge("next", "end_b"),
    ]
    for i in range(20):
        edges.extend(
            [
                edge("start", f"fork{i:02}"),
                edge(f"fork{i:02}", f"leaf{i:02}"),
                edge(f"noise_a{i}", "end_a"),
                edge(f"noise_b{i}", "end_b"),
            ]
        )
    data = search(graph(tmp_path, edges), "start", "end")
    assert [n["n"] for n in data["nodes"]] == ["start", "fork00", "leaf00", "next", "end_b", "end"]
    assert data["coverage"]["visited"] <= 64
    assert "fanin" in data["coverage"]["limits_hit"]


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


def test_path_requires_two_or_three_plain_selectors() -> None:
    for symbols in [("a",), ("a", "b", "c", "d"), ("a", "c_invalid@2"), ("a", "c_invalid@2", "b")]:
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


def test_required_intermediate_bypasses_direct_call_and_preserves_order(tmp_path: Path) -> None:
    edges = [edge("a", "e"), edge("a", "b"), edge("b", "c"), edge("c", "d"), edge("d", "e")]
    index = graph(tmp_path, edges)
    assert len(search(index, "a", "e")["hops"]) == 1
    data = search(index, "a", "e", via=symbol_handle("c"))
    assert [node["n"] for node in data["nodes"]] == list("abcde")
    assert len(data["hops"]) == 4
    assert data["coverage"]["visited"] == 5
    assert data == search(index, symbol_handle("a"), symbol_handle("e"), via="c")
    assert search(index, "a", "e", via="missing")["missing"] == ["via"]
    assert search(index, "x", "z", via="y")["missing"] == ["start", "via", "end"]
    for duplicate in ("a", "e"):
        assert search(index, "a", "e", via=symbol_handle(duplicate))["status"] == "same-symbol"
    assert search(index, "a", "a", via="c")["status"] == "same-symbol"


@pytest.mark.parametrize(
    ("edges", "leg"),
    [
        ([edge("a", "c"), edge("c", "b"), edge("b", "c")], "start-via"),
        ([edge("a", "x"), edge("x", "b"), edge("b", "x"), edge("x", "c")], "via-end"),
        (
            [edge("a", "b"), replace(edge("b", "c"), resolution=ResolutionMethod.UNIQUE_NAME)],
            "via-end",
        ),
        ([replace(edge("a", "b"), usage_kind="declared-type"), edge("b", "c")], "start-via"),
    ],
)
def test_intermediate_never_returns_cycles_or_partial_evidence(
    tmp_path: Path, edges: list[Relation], leg: str
) -> None:
    result = search(graph(tmp_path, edges), "a", "c", via="b")
    assert result["status"] == "not-found"
    assert result["coverage"]["failed_leg"] == leg
    assert not {"hops", "nodes", "src"}.intersection(result)


def test_intermediate_shares_limits_across_legs(tmp_path: Path) -> None:
    edges = [edge(str(i), str(i + 1)) for i in range(6)]
    edges += [edge("wide", f"x{i:03}") for i in range(128)]
    edges += [edge("wide", "other", line=3), edge("x000", "bridge"), edge("bridge", "last")]
    index = graph(tmp_path, edges)
    assert search(index, "0", "5", via="4")["status"] == "found"
    for via, leg in (("5", "start-via"), ("2", "via-end")):
        result = search(index, "0", "6", via=via)
        assert result["status"] == "not-found"
        assert result["coverage"]["failed_leg"] == leg
        assert result["coverage"]["limits_hit"] == ["depth"]
    wide = search(index, "wide", "last", via="bridge")
    assert wide["status"] == "found"
    assert wide["coverage"]["visited"] == 64
    assert {"nodes", "fanout"} <= set(wide["coverage"]["limits_hit"])


def test_intermediate_over_budget_withholds_both_legs(tmp_path: Path) -> None:
    huge = "x" * 2500
    data = search(graph(tmp_path, [edge("a", huge), edge(huge, "c")]), "a", "c", 500, via=huge)
    assert data["status"] == "over-budget"
    assert "nodes" not in data and "hops" not in data


def test_csharp_call_paths_require_receiver_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "ArrayFunctions.cs").write_text(
        "class ArrayFunctions {\n"
        "  void Add() {}\n"
        "  void Any(dynamic arguments) { arguments.Add(); }\n"
        "  void Start() { Add(); }\n"
        "}\n"
    )
    index_workspace(root)
    index = SymbolIndex(db_path(root))
    add = index.get_definition("Add")[0].id
    any_id = index.get_definition("Any")[0].id
    start = index.get_definition("Start")[0].id
    assert search(index, any_id, add)["status"] == "not-found"
    result = search(index, start, add)
    assert result["status"] == "found"
    assert result["hops"] == [
        {
            "file": "ArrayFunctions.cs",
            "line": 4,
            "use": "invocation",
            "res": "scoped",
            "conf": "medium",
        }
    ]
