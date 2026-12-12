import json
from typing import Any

import pytest

from research.context import path10
from synapse.core.navigation import estimate_tokens


def reply(*handles: str, budget: int = 2400) -> str:
    return json.dumps(
        {
            "status": "found",
            "nodes": [{"h": h} for h in handles],
            "hops": [{"src": 0, "res": "exact", "line": 2}] * (len(handles) - 1),
            "src": [{"text": handles[0]}],
            "payload_complete": True,
            "coverage": {"exhaustive": False},
            "budget": {"budget_tokens": budget, "estimated_tokens": 90},
        }
    )


def batch(resolution: str = "scoped") -> str:
    groups = [
        [h, h, 0, 1, [[0, 2, r, "medium", "invocation"]]]
        for h, r in (("x", "exact"), ("a", "exact"), ("weak", "unique-name"), ("b", resolution))
    ]
    return json.dumps({"symbols": [{"h": "z", "callers": groups}, {"h": "x", "callees": groups}]})


def test_gateway_preserves_primary_and_rebases_local_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[dict[str, Any]] = []

    def inspect(**args: Any) -> str:
        seen.append(args)
        return reply(*args["symbols"]) if args.get("mode") == "path" else batch()

    monkeypatch.setattr(path10, "synapse_inspect", inspect)
    wire = path10.alternative_inspect(
        symbols=["x", "z"], workspace_path="/frozen", mode="path", focus="source"
    )
    data = json.loads(wire)
    assert [a["symbols"] for a in seen] == [["x", "z"], ["x", "z"], ["x", "a"], ["a", "z"]]
    assert all(a["workspace_path"] == "/frozen" for a in seen)
    assert data["src"] == [{"text": "x"}]
    assert data["alternative"]["src"] == [{"text": "x"}, {"text": "a"}]
    assert [hop["src"] for hop in data["alternative"]["hops"]] == [0, 1]
    assert data["budget"]["estimated_tokens"] == estimate_tokens(wire)


@pytest.mark.parametrize("reason", ["weak", "longer", "missing", "budget"])
def test_failed_validation_never_changes_primary(reason: str) -> None:
    raw = reply("x", "a", "z", budget=50 if reason == "budget" else 2400)

    def inspect(**args: Any) -> str:
        if "mode" not in args:
            return batch("unique-name" if reason == "weak" else "exact")
        if reason == "longer":
            return reply("x", "other", "b")
        if reason == "missing":
            return '{"status":"not-found"}'
        assert reason == "budget"
        return reply(*args["symbols"])

    assert path10.supplement(raw, inspect, source=True) == raw


def test_plain_path_and_non_path_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    def inspect(**args: Any) -> str:
        if args.get("mode") != "path":
            return batch()
        data = json.loads(reply(*args["symbols"]))
        data.pop("src")
        for hop in data["hops"]:
            hop.pop("src")
        return json.dumps(data)

    monkeypatch.setattr(path10, "synapse_inspect", inspect)
    assert path10.alternative_inspect(symbols=["x", "z"]) == batch()
    alt = json.loads(path10.alternative_inspect(symbols=["x", "z"], mode="path"))["alternative"]
    assert alt["nodes"] == [{"h": "x"}, {"h": "a"}, {"h": "z"}]
    assert "src" not in alt


def test_miss_skips_batch_and_stale_edge_keeps_rejection() -> None:
    def inspect(**args: Any) -> str:
        if "mode" not in args:
            return batch()
        data = json.loads(reply(*args["symbols"]))
        if args["symbols"][0] == "x":
            data["src"] = []
            data["hops"][0].pop("src")
            data["hops"][0]["source_rejected"] = "stale"
        return json.dumps(data)

    miss = '{"status":"not-found"}'
    assert path10.supplement(miss, inspect, source=True) == miss
    data = json.loads(path10.supplement(reply("x", "z"), inspect, source=True))
    assert not data["payload_complete"]
    alt = data["alternative"]
    assert alt["source_omitted"] == 1
    assert alt["hops"][0]["source_rejected"] == "stale"
    assert alt["hops"][1]["src"] == 0
    assert alt["src"] == [{"text": "a"}]
