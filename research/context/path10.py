"""Frozen-workspace experiment: supplement a path with one distinct two-hop route."""

import json
from collections.abc import Callable
from typing import Any

from synapse.core.navigation import estimate_tokens
from synapse.mcp.tools import synapse_inspect

type Payload = dict[str, Any]


def _handles(symbol: Payload, group: str) -> list[str]:
    return [
        handle
        for handle, _, _, _, sites, *_ in symbol.get(group, [])
        if handle and any(site[2] in ("exact", "scoped") for site in sites)
    ]


def _via(primary: Payload, batch: Payload) -> str | None:
    nodes = primary["nodes"]
    used = {node["h"] for node in nodes}
    endpoints = {node["h"]: node for node in batch.get("symbols", [])}
    callers = set(_handles(endpoints.get(nodes[-1]["h"], {}), "callers"))
    for handle in _handles(endpoints.get(nodes[0]["h"], {}), "callees"):
        if handle in callers and handle not in used:
            return handle
    return None


def supplement(raw: str, inspect: Callable[..., str], *, source: bool) -> str:
    """Intersect one bounded batch, then recheck each edge with the path engine."""
    data = json.loads(raw)
    if data.get("status") != "found":
        return raw
    first, last = data["nodes"][0], data["nodes"][-1]
    batch = json.loads(inspect(symbols=[first["h"], last["h"]]))
    via = _via(data, batch)
    if via is None:
        return raw

    hops: list[Payload] = []
    excerpts: list[Payload] = []
    middle = None
    for pair in ([first["h"], via], [via, last["h"]]):
        edge = json.loads(
            inspect(symbols=pair, mode="path", focus="source" if source else "default")
        )
        if edge.get("status") != "found" or [n["h"] for n in edge["nodes"]] != pair:
            return raw
        start, end = edge["nodes"]
        if middle is None:
            if start != first:
                return raw
            middle = end
        elif start != middle or end != last:
            return raw
        (hop,) = edge["hops"]
        if "src" in hop:
            hop["src"] += len(excerpts)
        excerpts.extend(edge.get("src", []))
        hops.append(hop)

    route: Payload = {"status": "found", "nodes": [first, middle, last], "hops": hops}
    if source:
        route["src"] = excerpts
        missing = sum("src" not in hop for hop in hops)
        route["source_omitted"] = missing
        if missing:
            data["payload_complete"] = False
    data["alternative"] = route
    data["coverage"]["alternative"] = {"scope": "one-batch-two-hop", "exhaustive": False}
    budget = data["budget"]
    while True:
        wire = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        size = estimate_tokens(wire)
        if size > budget["budget_tokens"]:
            return raw
        if size == budget["estimated_tokens"]:
            return wire
        budget["estimated_tokens"] = size


def alternative_inspect(**kwargs: Any) -> str:
    """Drop-in for the local trial gateway on immutable corpora only."""
    raw = synapse_inspect(**kwargs)
    if kwargs.get("mode") != "path":
        return raw

    def inspect(**args: Any) -> str:
        return synapse_inspect(workspace_path=kwargs.get("workspace_path", "."), **args)

    return supplement(raw, inspect, source=kwargs.get("focus") == "source")
