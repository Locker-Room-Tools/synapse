import json
from typing import Any

import pytest

from research.context import path9
from synapse.core.navigation import estimate_tokens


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
