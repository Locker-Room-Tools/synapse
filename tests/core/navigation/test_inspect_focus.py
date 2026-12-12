"""Focus adjusts projection priorities within the existing inspection budget."""

import json
from pathlib import Path
from typing import cast, get_args

import pytest

from synapse.core.index import SymbolIndex, hash_source
from synapse.core.models import SymbolKind
from synapse.core.navigation import InspectFocus, InspectRequest, inspect_symbols
from tests.core.navigation.builders import (
    add_file,
    build_index,
    make_contains,
    make_reference,
    make_symbol,
)


@pytest.fixture
def graph(tmp_path: Path) -> SymbolIndex:
    index = build_index(tmp_path)
    path = "module.py"
    source = ("pass\n" * 100).encode()
    (tmp_path / path).write_bytes(source)
    anchor = make_symbol("main", "main", path, kind=SymbolKind.CLASS, end_line=100)
    peers = [
        make_symbol(f"p{i}", f"p{i}", path, line=i + 2, container_id="main") for i in range(30)
    ]
    relations = [make_contains("main", peer.id, path) for peer in peers]
    for i, peer in enumerate(peers):
        for start, end in (("main", peer.id), (peer.id, "main")):
            relations.append(
                make_reference(
                    f"{start}:{end}",
                    from_symbol_id=start,
                    to_symbol_id=end,
                    from_file_path=path,
                    to_file_path=path,
                    usage_kind="invocation" if i % 2 else "declared-type",
                    line=i + 2,
                )
            )
    add_file(index, path, [anchor, *peers], relations, content_hash=hash_source(source))
    return index


@pytest.mark.parametrize("focus", get_args(InspectFocus))
@pytest.mark.parametrize("budget", [500, 1400, 2400])
def test_focus_obeys_budget_and_keeps_exact_omissions(
    graph: SymbolIndex, tmp_path: Path, focus: InspectFocus, budget: int
) -> None:
    request = InspectRequest(("main",), token_budget=budget, focus=focus)
    raw = inspect_symbols(graph, request, workspace_root=tmp_path)
    assert raw == inspect_symbols(graph, request, workspace_root=tmp_path)
    assert len(raw) <= budget * 4
    payload = json.loads(raw)
    item = payload["symbols"][0]
    if "in_total" not in item:
        assert not payload["payload_complete"]
        return
    for direction, calls in (("in", "callers"), ("out", "callees")):
        sites = 0
        for key in (calls, f"refs_{direction}"):
            for row in item.get(key, []):
                for site in row[4]:
                    assert site[4] == ("invocation" if key == calls else "declared-type")
                    sites += 1
        assert sites + item.get(f"{direction}_omitted", 0) == item[f"{direction}_total"] == 30
    assert (
        payload["coverage"]["relations_returned"] + payload["coverage"]["relations_omitted"] == 60
    )


def test_single_anchor_uses_spare_space_for_requested_evidence(
    graph: SymbolIndex, tmp_path: Path
) -> None:
    def inspect(focus: InspectFocus) -> str:
        request = InspectRequest(("main",), focus=focus)
        return inspect_symbols(graph, request, workspace_root=tmp_path)

    baseline = inspect("default")
    assert baseline == inspect_symbols(graph, InspectRequest(("main",)), workspace_root=tmp_path)
    normal = json.loads(baseline)["symbols"][0]
    for key in ("callers", "callees"):
        focused = json.loads(inspect(key))["symbols"][0]
        assert len(focused[key]) == 15 > len(normal[key])
    impact = json.loads(inspect("impact"))["symbols"][0]
    assert impact["in_omitted"] == 6 < normal["in_omitted"]
    structure = json.loads(inspect("structure"))["symbols"][0]
    assert len(structure["children"]) == 24 > len(normal["children"])
    assert structure["children_total"] == 30
    source = json.loads(inspect("source"))["symbols"][0]["src"]
    assert source["lines"] == [1, 80]
    assert source["remaining_lines"] == 20
    page = inspect_symbols(graph, InspectRequest((source["next"],)), workspace_root=tmp_path)
    assert json.loads(page)["continuations"][0]["lines"] == [81, 100]


def test_reject_invalid_or_conflicting_focus() -> None:
    with pytest.raises(ValueError, match="focus"):
        InspectRequest(("main",), focus=cast(InspectFocus, "all"))
    with pytest.raises(ValueError, match="focus"):
        InspectRequest(("main",), focus="callers", line=4)
    with pytest.raises(ValueError, match="focus"):
        InspectRequest(("main", "c_invalid@2"), focus="source")


def test_structure_finds_declarations_beyond_an_import_heavy_head(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    path = "app.py"
    imports = [
        make_symbol(f"i{i}", f"name{i}", path, kind=SymbolKind.IMPORT, line=i + 1)
        for i in range(20)
    ]
    functions = [make_symbol(f"f{i}", f"fn{i}", path, line=i + 21) for i in range(12)]
    add_file(index, path, [*imports, *functions])
    cases: dict[InspectFocus, str] = {"default": "name", "structure": "fn"}
    for focus, prefix in cases.items():
        request = InspectRequest(("f1",), focus=focus)
        payload = json.loads(inspect_symbols(index, request, workspace_root=tmp_path))
        item = payload["symbols"][0]
        assert item["siblings_omitted"] == 21
        assert len(item["siblings"]) == 10
        assert all(peer["n"].startswith(prefix) and peer["n"] != "fn1" for peer in item["siblings"])
