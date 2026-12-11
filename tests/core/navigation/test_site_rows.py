"""Public inspection wire format, including absent evidence and budget pressure."""

import json
from dataclasses import replace
from pathlib import Path

from synapse.core.models import Confidence, ResolutionMethod
from synapse.core.navigation import InspectRequest, inspect_symbols
from tests.core.navigation.builders import (
    add_file,
    build_index,
    decode_inspection,
    make_reference,
    make_symbol,
)


def test_sites_share_one_header_and_keep_missing_values_in_place(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    target = make_symbol("target", "run", "impl.py", line=10)
    caller = make_symbol("caller", "main", "app.py", line=20)
    call = make_reference(
        "call",
        from_symbol_id=caller.id,
        to_symbol_id=target.id,
        from_file_path=caller.file_path,
        to_file_path=target.file_path,
        line=21,
        resolution=ResolutionMethod.SCOPED,
        confidence=Confidence.MEDIUM,
    )
    legacy = replace(
        call,
        id="legacy",
        start_line=None,
        resolution=None,
        usage_kind=None,
        confidence=Confidence.LOW,
    )
    add_file(index, target.file_path, [target])
    add_file(index, caller.file_path, [caller], [call, legacy])
    request = InspectRequest(symbols=(target.id, caller.id))
    raw = inspect_symbols(index, request, workspace_root=tmp_path)
    payload = decode_inspection(raw)
    assert raw.count('"site_fields"') == 1
    assert payload["site_fields"] == ["f", "l", "res", "conf", "use"]
    source = payload["files"].index(caller.file_path)
    incoming, outgoing = payload["symbols"]
    assert outgoing["callees"][0]["l"] == 10
    for entry, calls, refs in ((incoming, "callers", "refs_in"), (outgoing, "callees", "refs_out")):
        assert entry[calls][0]["sites"] == [[source, 21, "scoped", "medium", "invocation"]]
        assert entry[refs][0]["sites"] == [[source, None, None, "low", None]]
    assert payload["coverage"]["relations_returned"] == 4


def test_header_tracks_visible_hypotheses_even_without_relations(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    target = make_symbol("target", "run", "impl.py")
    add_file(index, target.file_path, [target])
    request = InspectRequest(symbols=(target.id,))
    assert "site_fields" not in json.loads(inspect_symbols(index, request, workspace_root=tmp_path))

    path = "other.py"
    loose = make_reference(
        "loose",
        from_symbol_id=None,
        to_symbol_id=None,
        from_file_path=path,
        to_name=target.name,
        resolution=ResolutionMethod.UNRESOLVED,
        usage_kind="x" * 2500,
    )
    add_file(index, path, [], [loose])
    payload = json.loads(inspect_symbols(index, request, workspace_root=tmp_path))
    assert payload["coverage"]["relations_returned"] == 0
    assert "group_fields" not in payload
    assert payload["site_fields"] == ["f", "l", "res", "conf", "use"]
    assert payload["symbols"][0]["hypotheses"] == [
        [payload["files"].index(path), 1, "unresolved", "high", loose.usage_kind]
    ]
    tight = inspect_symbols(index, replace(request, token_budget=500), workspace_root=tmp_path)
    assert len(tight) <= 2000
    trimmed = json.loads(tight)
    assert trimmed["coverage"]["hypotheses_omitted"] == 1
    assert "site_fields" not in trimmed
    assert path not in trimmed["files"]
