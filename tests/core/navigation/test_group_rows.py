"""Wire-level checks for packed endpoints, independent of the test decoder."""

import json
from pathlib import Path

from synapse.core.index import symbol_handle
from synapse.core.models import Confidence, ResolutionMethod, SymbolKind
from synapse.core.navigation import InspectRequest, inspect_symbols
from tests.core.navigation.builders import add_file, build_index, make_reference, make_symbol


def test_unknown_endpoints_keep_only_known_fields_and_site_omissions(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    target = make_symbol("target", "run", "impl.py", line=10)
    incoming = [
        make_reference(
            f"call-{line}",
            from_symbol_id=None,
            to_symbol_id=target.id,
            from_file_path="app.py",
            line=line,
        )
        for line in range(1, 6)
    ]
    unresolved = make_reference(
        "unknown",
        from_symbol_id=target.id,
        to_symbol_id=None,
        from_file_path="impl.py",
        to_name="lookup",
        resolution=ResolutionMethod.UNRESOLVED,
        confidence=Confidence.LOW,
        line=11,
    )
    add_file(index, "impl.py", [target], [unresolved])
    add_file(index, "app.py", [], incoming)
    raw = inspect_symbols(index, InspectRequest((target.id,)), workspace_root=tmp_path)
    payload = json.loads(raw)
    assert raw.count('"group_fields"') == 1
    assert payload["group_fields"] == ["h", "n", "f", "l", "sites", "more"]
    assert payload["files"] == ["impl.py", "app.py"]
    (entry,) = payload["symbols"]
    sites = [[1, line, "exact", "high", "invocation"] for line in range(1, 4)]
    assert entry["callers"] == [[None, None, 1, None, sites, 2]]
    assert entry["callees"] == [
        [None, "lookup", None, None, [[0, 11, "unresolved", "low", "invocation"]]]
    ]
    assert entry["in_omitted"] == payload["coverage"]["relations_omitted"] == 2


def test_packed_endpoint_handle_is_followable_and_excluded_from_class_peers(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    parent = make_symbol("C", "C", "app.py", kind=SymbolKind.CLASS)
    methods = [
        make_symbol(name, name, "app.py", line=line, kind=SymbolKind.METHOD, container_id="C")
        for line, name in ((10, "run"), (20, "store"), (30, "read"))
    ]
    call = make_reference(
        "write", from_symbol_id="run", to_symbol_id="store", from_file_path="app.py", line=11
    )
    add_file(index, "app.py", [parent, *methods], [call])
    result = json.loads(inspect_symbols(index, InspectRequest(("run",)), workspace_root=tmp_path))
    (entry,) = result["symbols"]
    (row,) = entry["callees"]
    assert row == [
        symbol_handle("store"),
        "store",
        0,
        20,
        [[0, 11, "exact", "high", "invocation"]],
    ]
    assert [peer["h"] for peer in entry["class_peers"]] == [symbol_handle("read")]
    follow = inspect_symbols(index, InspectRequest((row[0],)), workspace_root=tmp_path)
    assert json.loads(follow)["symbols"][0]["callers"][0][0] == entry["h"]
