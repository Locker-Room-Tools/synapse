"""Measure single-name candidate loss on the frozen cycle 59 endpoint pairs."""

import json
import sys
from collections import Counter, defaultdict
from functools import cache
from importlib import import_module
from pathlib import Path
from typing import Any

from research.benchmarks.follow60 import lookup
from research.navigation.fallback59 import encode
from synapse.core.index import SymbolIndex
from synapse.core.workspace import db_file_path


def policies(normal: dict[str, Any], exact: dict[str, Any]) -> dict[str, bool]:
    """Choose the compact page using only the two replies, without the target handle."""
    group = exact["groups"][0]
    shown = {row["h"] for key in ("matches", "weak") for row in normal.get(key, [])}
    candidates = {row[0] for row in group["rows"]}
    complete = bool(candidates) and len(candidates) == group["total"]
    return {
        "normal": False,
        "exact": True,
        "complete": complete,
        "preserve": complete and bool(shown) and shown <= candidates,
    }


def measure(root: Path, handles: set[str], totals: dict[str, Counter[str]]) -> None:
    tokenize = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    index = SymbolIndex(db_file_path(root), read_only=True)
    with index.read_session() as reads:
        symbols = reads.get_symbols_by_handles(sorted(handles))
    if symbols.keys() != handles:
        raise ValueError(f"Unresolved handles for {root.name}")

    @cache
    def pages(term: str) -> tuple[set[str], set[str], set[str], int, int, dict[str, bool]]:
        def page(arm: str) -> dict[str, Any]:
            data: dict[str, Any] = json.loads(lookup(index, root, arm, 1, ((term, ""),)))
            return dict(data["evidence"])

        normal, exact = page("normal"), page("exact")
        ranked = {r["h"] for r in normal.get("matches", [])}
        weak = {r["h"] for r in normal.get("weak", [])}
        compact = {r[0] for r in exact["groups"][0]["rows"]}
        costs = [len(tokenize(encode(p))) for p in (normal, exact)]
        return ranked, ranked | weak, compact, costs[0], costs[1], policies(normal, exact)

    for handle, symbol in symbols.items():
        name = symbol.name
        for variant, term in (("whole", name), ("prefix", name[:-1]), ("case", name.swapcase())):
            if not term or (variant != "whole" and term == name):
                continue
            ranked, shown, compact, normal_cost, exact_cost, choices = pages(term)
            for policy, use_exact in choices.items():
                score = totals[f"{variant}/{policy}"]
                found = handle in (compact if use_exact else ranked)
                visible = handle in (compact if use_exact else shown)
                score.update(
                    queries=1,
                    compact=int(use_exact),
                    tokens=exact_cost if use_exact else normal_cost,
                    ranked=int(found),
                    visible=int(visible),
                    lost=int(handle in ranked and not found),
                    lost_visible=int(handle in shown and not visible),
                )


if __name__ == "__main__":
    projects: dict[Path, set[str]] = defaultdict(set)
    for fixture in sys.argv[1:]:
        with Path(fixture).open() as stream:
            for path, pair, *_ in map(json.loads, stream):
                projects[Path(path)].update(pair)
    scores: dict[str, Counter[str]] = defaultdict(Counter)
    for root, handles in projects.items():
        measure(root, handles, scores)
    print(json.dumps(scores, indent=2))
