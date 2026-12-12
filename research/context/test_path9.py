import json
from pathlib import Path
from typing import Any

import pytest

from research.context import path9, path9_replay
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, estimate_tokens


def reply(*indexes: int | None) -> str:
    hops: list[dict[str, Any]] = []
    for line, i in enumerate(indexes, 1):
        site: dict[str, Any] = {"line": line, "res": "exact"}
        if i is None:
            site["source_rejected"] = "stale"
        else:
            site.update(src=i, column=1, omitted=[0, 0])
        hops.append(site)
    return json.dumps(
        {
            "hops": hops,
            "src": [{"text": "é"}, {"text": "last"}][: len(set(indexes) - {None})],
            "coverage": {"source_omitted": indexes.count(None), "limits_hit": ["depth"]},
            "payload_complete": None not in indexes,
            "budget": {"budget_tokens": 2400, "complete": True, "estimated_tokens": 100},
        }
    )


def test_project_by_hop_not_file_order() -> None:
    raw = reply(1, None, 0)
    for wire, kept, omitted, text in (
        (path9.project(raw, "last"), 2, 0, "é"),
        (path9.project(raw, "first"), 0, 2, "last"),
    ):
        data = json.loads(wire)
        assert data["src"] == [{"text": text}]
        assert data["hops"][kept]["src"] == 0
        assert data["hops"][omitted] == {"line": omitted + 1, "res": "exact"}
        assert data["hops"][1]["source_rejected"] == "stale"
        assert data["coverage"] == {"source_omitted": 2, "limits_hit": ["depth"]}
        assert not data["payload_complete"]
        assert data["budget"]["estimated_tokens"] == estimate_tokens(wire)


def test_failed_selection_does_not_substitute_another_site() -> None:
    data = json.loads(path9.project(reply(0, None), "last"))
    assert data["src"] == []
    assert data["coverage"]["source_omitted"] == 2
    assert data["hops"][-1]["source_rejected"] == "stale"


def test_shared_windows_keep_all_links() -> None:
    data = json.loads(path9.project(reply(1, 0, 1), "last"))
    assert [hop.get("src") for hop in data["hops"]] == [0, None, 0]
    assert data["coverage"]["source_omitted"] == 1


@pytest.mark.parametrize("raw", [reply(0), reply(0, 0), reply(None), '{"status":"not-found"}'])
def test_nothing_to_drop(raw: str) -> None:
    assert path9.project(raw, "last") == raw


def test_only_focused_path_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = reply(0, 1)
    monkeypatch.setattr(path9, "synapse_inspect", lambda **kwargs: raw)
    assert path9.selective_inspect(mode="path") == raw
    assert path9.selective_inspect(focus="source") == raw
    assert path9.selective_inspect(mode="path", focus="source") == path9.project(raw, "last")


def test_scenario_replay_tracks_key_overlap_and_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = path9_replay.owner_case()
    path = tmp_path / case.start_file
    path.parent.mkdir(parents=True)
    path.write_text("x\n" * 155)
    data = json.loads(reply(0, 1))
    data["status"] = "found"
    data["nodes"] = [
        {"n": name, "file": file, "h": name}
        for name, file in [
            (case.start, case.start_file),
            (case.via, case.via_file),
            (case.end, case.end_file),
        ]
    ]
    for i, line in enumerate([case.first, case.second]):
        data["hops"][i].update(file=case.start_file, line=line, use="invocation")
        data["src"][i].update(lines=[line, line], text="x")

    def inspect(index: SymbolIndex, request: InspectRequest, workspace_root: Path) -> str:
        if request.mode == "path":
            return json.dumps(data)
        assert request.line in (case.first, case.second)
        return json.dumps({"window": {"lines": [request.line, request.line], "text": "x"}})

    monkeypatch.setattr(path9_replay, "orient_pair", lambda *args: (("a", "b"), 3))
    monkeypatch.setattr(path9_replay, "inspect_symbols", inspect)
    result = path9_replay.measure(tmp_path, SymbolIndex(tmp_path / "test.db"), case, len)
    assert result["verified"] == 1
    assert result["all_hits"] == 2
    assert result["first_hits"] == result["last_hits"] == 1
    assert result["first_extra"] > 0 and result["last_extra"] > 0
    data["hops"][0]["line"] = 169
    with pytest.raises(ValueError, match="Unexpected route"):
        path9_replay.measure(tmp_path, SymbolIndex(tmp_path / "test.db"), case, len)
