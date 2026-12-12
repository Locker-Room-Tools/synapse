"""Research-only projection of path caller excerpts. No graph or reader changes."""

import json
from typing import Any, Literal

from synapse.core.navigation import estimate_tokens
from synapse.mcp.tools import synapse_inspect


def project(raw: str, keep: Literal["first", "last"]) -> str:
    """Keep the selected hop's window, including any sites sharing that window."""
    data = json.loads(raw)
    if not data.get("src") or not data.get("hops"):
        return raw
    hops = data["hops"]
    selected = hops[0 if keep == "first" else -1].get("src")
    if len(data["src"]) == 1 and selected == 0:
        return raw

    data["src"] = [] if selected is None else [data["src"][selected]]
    for hop in hops:
        if "src" not in hop:
            continue
        if hop["src"] == selected:
            hop["src"] = 0
        else:
            for field in ("src", "column", "omitted"):
                del hop[field]
    data["coverage"]["source_omitted"] = sum("src" not in hop for hop in hops)
    data["payload_complete"] = False

    # Starting at zero, converge on the serialized width of the estimate itself.
    budget = data["budget"]
    budget["estimated_tokens"] = 0
    while True:
        wire = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        estimate = estimate_tokens(wire)
        if estimate == budget["estimated_tokens"]:
            return wire
        budget["estimated_tokens"] = estimate


def selective_inspect(**kwargs: Any) -> str:
    """Gateway arm for the same keyword requests as the all-hop source control."""
    raw = synapse_inspect(**kwargs)
    if kwargs.get("mode") == "path" and kwargs.get("focus") == "source":
        return project(raw, "last")
    return raw
