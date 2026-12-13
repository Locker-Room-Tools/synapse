"""Research projection of a single, already bounded orientation reply."""

import json

_FIELDS = ("h", "n", "k", "f", "l", "m", "t", "in", "ep")
_GROUPS = ("matches", "weak")


def compact(raw: str) -> str:
    """Share field names across ranked and weak rows. Keep original budget metadata."""
    page = json.loads(raw)
    rows = [row for key in _GROUPS for row in page.get(key, [])]
    if len(rows) < 2 or "match_fields" in page:
        return raw

    used = set().union(*(row.keys() for row in rows))
    if used.difference(_FIELDS) or any(None in row.values() for row in rows):
        return raw
    fields = [field for field in _FIELDS if field in used]
    for key in _GROUPS:
        if key in page:
            packed = []
            for row in page[key]:
                values = [row.get(field) for field in fields]
                while values and values[-1] is None:
                    values.pop()
                packed.append(values)
            page[key] = packed

    result = json.dumps({"match_fields": fields, **page}, ensure_ascii=False, separators=(",", ":"))
    return result if len(result) < len(raw) else raw
