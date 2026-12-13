"""Price lossless source references offline, keeping the RC5 selection and metadata."""

import json
import sys
from collections import Counter
from functools import cache
from importlib import import_module
from itertools import combinations
from typing import Any

from research.benchmarks.trial import wire

type Row = dict[str, Any]


def windows(page: Row) -> dict[int, tuple[int, int, int]]:
    valid = {}
    for i, symbol in enumerate(page.get("symbols", [])):
        src = symbol.get("src", {})
        text = src.get("text")
        if not isinstance(text, str) or not text:
            continue
        first, last = src["lines"]
        if first >= 1 and text.count("\n") == last - first:
            valid[i] = symbol["f"], first, last
    return valid


def relation(left: tuple[int, int, int], right: tuple[int, int, int]) -> str | None:
    f, a, b = left
    g, c, d = right
    if f != g or b < c or d < a:
        return None
    if left == right:
        return "equal"
    if (a <= c and d <= b) or (c <= a and b <= d):
        return "contained"
    return "partial"


def extract(page: Row, i: int, owner: int) -> str:
    symbols = page["symbols"]
    child, parent = symbols[i], symbols[owner]
    first, last = child["src"]["lines"]
    start, end = parent["src"]["lines"]
    text = parent["src"]["text"]
    if (
        child["f"] != parent["f"]
        or not start <= first <= last <= end
        or not isinstance(text, str)
        or text.count("\n") != end - start
    ):
        raise ValueError("Invalid source reference")
    return "\n".join(text.split("\n")[first - start : last - start + 1])


def pack(page: Row) -> Counter[str]:
    """Mutate only text. Retain the longest visible owner and avoid reference chains."""
    spans = windows(page)
    counts: Counter[str] = Counter()
    for left, right in combinations(spans.values(), 2):
        if kind := relation(left, right):
            counts[kind] += 1
    owners: list[int] = []
    for i in sorted(spans, key=lambda k: spans[k][1] - spans[k][2]):
        f, first, last = spans[i]
        src = page["symbols"][i]["src"]
        for owner in owners:
            g, start, end = spans[owner]
            ref = {"from": owner}
            if (
                f == g
                and start <= first <= last <= end
                and len(wire(src["text"])) > len(wire(ref))
                and extract(page, i, owner) == src["text"]
            ):
                src["text"] = ref
                counts["refs"] += 1
                counts["lines"] += last - first + 1
                break
        else:
            owners.append(i)
    return counts


def unpack(page: Row) -> None:
    owners = windows(page)
    for i, symbol in enumerate(page.get("symbols", [])):
        src = symbol.get("src", {})
        ref = src.get("text")
        if isinstance(ref, dict):
            owner = ref.get("from")
            if type(owner) is not int or owner not in owners:
                raise ValueError("Missing source owner")
            src["text"] = extract(page, i, owner)


def share_siblings(page: Row) -> int:
    """Compare only complete ordered arrays in the same file, independent of source."""
    owners: dict[tuple[int, str], int] = {}
    refs = 0
    for i, symbol in enumerate(page.get("symbols", [])):
        if siblings := symbol.get("siblings"):
            key = symbol["f"], wire(siblings)
            owner = owners.setdefault(key, i)
            if owner != i:
                symbol["siblings"] = {"from": owner}
                refs += 1
    return refs


def restore_siblings(page: Row) -> None:
    for i, symbol in enumerate(page.get("symbols", [])):
        if isinstance(ref := symbol.get("siblings"), dict):
            owner = ref["from"]
            if type(owner) is not int or not 0 <= owner < i:
                raise ValueError("Invalid sibling owner")
            source = page["symbols"][owner]
            if source["f"] != symbol["f"] or not isinstance(source.get("siblings"), list):
                raise ValueError("Invalid sibling list")
            symbol["siblings"] = source["siblings"]


@cache
def encoding() -> Any:
    return import_module("tiktoken").get_encoding("o200k_base")


def price(raw: str) -> Counter[str]:
    page = json.loads(raw)
    metrics = pack(page)
    packed = wire(page)
    unpack(page)
    if wire(page) != raw or len(packed) > len(raw):
        raise ValueError("Changed evidence or increased payload")
    tokens = encoding().encode_ordinary
    before = len(tokens(raw))
    after = len(tokens(packed)) if metrics["refs"] else before
    refs = share_siblings(page)
    sibling_cost = len(tokens(wire(page))) if refs else before
    restore_siblings(page)
    if wire(page) != raw:
        raise ValueError("Changed sibling evidence")
    metrics.update(sibling_refs=refs, sibling_pages=int(refs > 0), sibling_cost=sibling_cost)
    for symbol in page.get("symbols", []):
        src = symbol.get("src", {})
        if "text" in src:
            src["text"] = ""
    metrics.update(
        pages=1,
        multi=int(len(page.get("symbols", [])) >= 2),
        before=before,
        after=after,
        empty=len(tokens(wire(page))),
        changed=int(metrics["refs"] > 0),
        more=int(after > before),
        overlap=int(any(metrics[k] for k in ("equal", "contained", "partial"))),
    )
    return metrics


if __name__ == "__main__":
    for line in sys.stdin:
        project, raw = json.loads(line)
        print(wire([project, price(raw)]))
