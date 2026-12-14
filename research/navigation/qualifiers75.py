"""Offline cost probe for qualified names repeated in packed orientation rows."""

import json

from synapse.core.navigation.budget import estimate_tokens, serialize

HINT = " Integer q copies that earlier row's q (zero-based across matches then weak)."


def project(raw: str, *, restore: bool = False) -> str:
    page = json.loads(raw)
    fields = page.get("match_fields", [])
    if fields[-1:] != ["q"]:
        return raw
    first: dict[str, int] = {}
    literals: dict[int, str] = {}
    for i, row in enumerate(page["matches"] + page.get("weak", [])):
        if len(row) < len(fields):
            continue
        value = row[-1]
        if isinstance(value, str):
            if restore:
                literals[i] = value
            elif first.setdefault(value, i) != i:
                row[-1] = first[value]
        elif restore and type(value) is int and value in literals:
            row[-1] = literals[value]
        else:
            raise ValueError("Expected a qualified name or a direct reference to an earlier name")
    page["budget"]["estimated_tokens"] = 0
    page["budget"]["estimated_tokens"] = estimate_tokens(serialize(page))
    return serialize(page)
