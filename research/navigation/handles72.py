"""Price a reply-local handle dictionary on ordinary inspection JSON lines."""

import json
import sys
from collections import Counter
from collections.abc import Iterator
from typing import Any

from research.benchmarks.trial import wire
from research.navigation.overlap70 import Row, encoding
from synapse.core.index import is_symbol_handle


def slots(page: Row) -> Iterator[tuple[Any, str | int, tuple[Any, ...]]]:
    """Only typed handle positions, never arbitrary strings, source or continuation tokens."""
    for symbol in page["symbols"]:
        yield symbol, "h", ()
        if "parent" in symbol:
            yield symbol["parent"], "h", ("parent", *symbol["parent"].values())
        for field in ("children", "siblings", "class_peers"):
            rows = symbol.get(field, [])
            if isinstance(rows, list):
                for row in rows:
                    yield row, "h", (field, *row.values())
        for field in ("callers", "callees", "refs_in", "refs_out"):
            for group in symbol.get(field, []):
                index = page["group_fields"].index("h")
                if group[index] is not None:
                    yield group, index, ("endpoint", *group[:4])
    for field in ("truncated", "shortened", "omitted", "stale", "unavailable"):
        handles = page["coverage"].get("source_" + field, [])
        for i in range(len(handles)):
            yield handles, i, ()


def pack(page: Row) -> Counter[str]:
    counts: Counter[str] = Counter()
    declarations: Counter[tuple[Any, ...]] = Counter()
    for row, key, declaration in slots(page):
        handle = row[key]
        if not isinstance(handle, str) or not is_symbol_handle(handle):
            raise ValueError("Expected a complete handle")
        counts[handle] += 1
        if declaration:
            declarations[declaration] += 1
    repeated = [h for h, n in counts.items() if n > 1]
    if repeated:
        page["handles"] = repeated
        indexes = {h: i for i, h in enumerate(repeated)}
        for row, key, _ in slots(page):
            row[key] = indexes.get(row[key], row[key])
    return Counter(
        occurrences=counts.total(),
        repeats=counts.total() - len(counts),
        declarations=declarations.total(),
        duplicate_rows=declarations.total() - len(declarations),
    )


def restore(page: Row) -> None:
    handles = page.pop("handles", [])
    if (
        not isinstance(handles, list)
        or not all(isinstance(h, str) and is_symbol_handle(h) for h in handles)
        or len(set(handles)) != len(handles)
    ):
        raise ValueError("Invalid handle dictionary")
    for row, key, _ in slots(page):
        ref = row[key]
        if isinstance(ref, str) and is_symbol_handle(ref):
            continue
        if type(ref) is not int or not 0 <= ref < len(handles):
            raise ValueError("Invalid handle index")
        row[key] = handles[ref]


def price(raw: str) -> Counter[str]:
    page = json.loads(raw)
    metrics = pack(page)
    packed = wire(page)
    restore(page)
    if wire(page) != raw:
        raise ValueError("Changed evidence")
    tokens = encoding().encode_ordinary
    before = len(tokens(raw))
    after = len(tokens(packed)) if len(packed) < len(raw) else before
    metrics.update(
        pages=1,
        changed=int(len(packed) < len(raw)),
        before=before,
        after=after,
        more=int(after > before),
    )
    return metrics


if __name__ == "__main__":
    total: Counter[str] = Counter()
    for line in sys.stdin:
        total.update(price(line.rstrip("\n")))
    print(wire(total))
