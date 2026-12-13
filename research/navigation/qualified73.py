"""Measure suffix ranking against complete overload sets on frozen C# indexes."""

import json
import sqlite3
import sys
from collections import defaultdict
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from research.benchmarks.trial import wire
from synapse.core.index import SymbolIndex, is_generated_path, is_test_path
from synapse.core.navigation import OrientRequest, orient, orient_workspace
from synapse.core.navigation.matching import TermMatch
from synapse.core.workspace import db_file_path

COMPETITORS = {
    "nodatime-3.2.2": ("TicksPerDay", "NanosecondsPerTick", "TickArithmetic", "FromNanoseconds"),
    "serilog-4.2.0": ("Push", "ContextStackBookmark", "PropertyEnricher", "EnricherStack"),
    "FluentValidation-11.11.0": ("NotNull", "NotEmpty", "CascadeMode", "Validate"),
}
original_rank = orient._rank_key


def suffix_rank(candidate: orient._Candidate, totals: dict[str, int]) -> tuple[int | str, ...]:
    qualified = candidate.symbol.qualified_name or ""
    if any("." in term and qualified.endswith("." + term) for term in candidate.name_terms):
        candidate = replace(candidate, match=TermMatch.EXACT)
    return original_rank(candidate, totals)


def page(
    root: Path, index: SymbolIndex, terms: tuple[str, ...]
) -> tuple[set[str], set[str], set[str]]:
    raw = orient_workspace(index, OrientRequest(terms=terms, packed=True), workspace_root=root)
    data = json.loads(raw)

    def rows(field: str) -> set[str]:
        return {r[0] if isinstance(r, list) else r["h"] for r in data.get(field, [])}

    top = rows("matches")
    exact = {
        r[0] if isinstance(r, list) else r["h"]
        for r in data["matches"]
        if (r[5] if isinstance(r, list) else r["m"]) == "exact"
    }
    return top, top | rows("weak"), exact


def probe(root: Path) -> None:
    db = db_file_path(root)
    index = SymbolIndex(db, read_only=True)
    groups: dict[tuple[str, str], set[str]] = defaultdict(set)
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        for path, qualified, handle in conn.execute(
            "SELECT file_path,qualified_name,handle FROM symbols WHERE kind='method' "
            "AND qualified_name LIKE '%.%.%' ORDER BY file_path,qualified_name,handle"
        ):
            if not is_generated_path(path) and not is_test_path(path):
                groups[path, qualified].add(handle)
    for (path, qualified), targets in groups.items():
        if not 2 <= len(targets) <= 6:
            continue
        _, owner, name = qualified.rsplit(".", 2)
        others = tuple(s for s in COMPETITORS[root.name] if s != name)
        for label, query in (("suffix", owner + "." + name), ("full", qualified), ("bare", name)):
            terms = (query, Path(path).name, *others)
            top, all_hits, exact = page(root, index, terms)
            with patch.object(orient, "_rank_key", suffix_rank):
                ranked, visible, _ = page(root, index, terms)
            print(
                wire(
                    dict(
                        project=root.name,
                        qualified=qualified,
                        kind=label,
                        top=targets <= top,
                        after=targets <= ranked,
                        visible=targets <= all_hits,
                        visible_after=targets <= visible,
                        lost_top=len(exact - ranked),
                        lost_visible=len(exact - visible),
                        changed=top != ranked or all_hits != visible,
                    )
                )
            )


if __name__ == "__main__":
    roots = json.loads(Path(sys.argv[1]).read_text())
    for project in COMPETITORS:
        probe(Path(roots[project]))
