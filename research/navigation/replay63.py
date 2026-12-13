"""Measure space for qualified names on same-file collisions in packed orientation."""

import json
import sys
from collections import Counter, defaultdict
from importlib import import_module
from pathlib import Path

from research.benchmarks.trial63 import project
from research.navigation.fallback59 import encode
from research.navigation.replay62 import probes, unpack
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.navigation import OrientRequest, estimate_tokens, orient_workspace
from synapse.core.workspace import db_file_path


def annotate(packed: str, names: dict[str, str], limit: int) -> str:
    page = json.loads(packed)
    fields = page.get("match_fields")
    if not fields:
        return packed
    rows = [*page["matches"], *page.get("weak", [])]
    file, name, handle = (fields.index(k) for k in ("f", "n", "h"))
    counts = Counter((r[file], r[name]) for r in rows)
    changed = False
    for row in rows:
        qualified = names.get(row[handle])
        if counts[row[file], row[name]] > 1 and qualified and qualified != row[name]:
            row.extend([None] * (len(fields) - len(row)))
            row.append(qualified)
            changed = True
    if not changed:
        return packed
    fields.append("q")
    page["budget"]["estimated_tokens"] = 0
    page["budget"]["estimated_tokens"] = estimate_tokens(encode(page))
    result = encode(page)
    return result if len(result) <= limit else packed


def measure(projects: dict[Path, set[str]]) -> dict[str, Counter[str]]:
    tokenize = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    totals: dict[str, Counter[str]] = defaultdict(Counter)
    for root, handles in projects.items():
        index = SymbolIndex(db_file_path(root), read_only=True)
        for group, terms, _, _ in probes(index, root, handles):
            raw = orient_workspace(index, OrientRequest(terms), workspace_root=root)
            packed = project(raw, "compact", "orient")
            page = unpack(packed)
            rows = [*page["matches"], *page.get("weak", [])]
            keys = [r["h"] for r in rows]
            with index.read_session() as reads:
                symbols = reads.get_symbols_by_handles(keys) if keys else {}
            names = {
                symbol_handle(s.id): s.qualified_name for s in symbols.values() if s.qualified_name
            }
            extra = annotate(packed, names, len(raw))
            for variant in (packed, extra):
                decoded = unpack(variant)
                decoded["budget"]["estimated_tokens"] = json.loads(raw)["budget"][
                    "estimated_tokens"
                ]
                for r in [*decoded["matches"], *decoded.get("weak", [])]:
                    if "q" in r:
                        assert r.pop("q") == names[r["h"]]
                assert encode(decoded) == raw
                assert len(variant) <= len(raw) <= 3200
            totals[group].update(
                dict(
                    queries=1,
                    packed=int(raw != packed),
                    annotated=int(extra != packed),
                    original=len(tokenize(raw)),
                    compact=len(tokenize(packed)),
                    qualified=len(tokenize(extra)),
                )
            )
    return totals


if __name__ == "__main__":
    projects: dict[Path, set[str]] = defaultdict(set)
    for fixture in sys.argv[1:]:
        with Path(fixture).open() as stream:
            for path, pair, *_ in map(json.loads, stream):
                projects[Path(path)].update(pair)
    print(json.dumps(measure(projects), indent=2))
