"""Measure compact orientation on frozen cycle 59 endpoint pairs."""

import json
import sqlite3
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import closing
from importlib import import_module
from pathlib import Path
from time import process_time_ns
from typing import Any

from research.navigation.fallback59 import encode
from research.navigation.orient62 import compact
from synapse.core.index import SymbolIndex
from synapse.core.navigation import OrientRequest, orient_workspace
from synapse.core.workspace import db_file_path


def unpack(raw: str) -> dict[str, Any]:
    page: dict[str, Any] = json.loads(raw)
    if fields := page.pop("match_fields", None):
        for key in ("matches", "weak"):
            if key in page:
                page[key] = [
                    {k: v for k, v in zip(fields, row, strict=False) if v is not None}
                    for row in page[key]
                ]
    return page


def probes(
    index: SymbolIndex, root: Path, handles: set[str]
) -> Iterator[tuple[str, tuple[str, ...], str, str]]:
    with index.read_session() as reads:
        symbols = reads.get_symbols_by_handles(sorted(handles))
    assert symbols.keys() == handles

    # Ground truth and controls are prepared before timing. Neither is passed to compact.
    with closing(sqlite3.connect(f"{db_file_path(root).as_uri()}?mode=ro", uri=True)) as db:
        counts = dict(
            db.execute("SELECT name, count(*) FROM symbols WHERE kind <> 'import' GROUP BY name")
        )
        empty = list(
            db.execute(
                "SELECT path FROM files WHERE NOT EXISTS "
                "(SELECT 1 FROM symbols WHERE file_id=files.id AND kind <> 'import') ORDER BY path"
            )
        )
    for handle, symbol in symbols.items():
        name = symbol.name
        for variant, term in (("whole", name), ("prefix", name[:-1]), ("case", name.swapcase())):
            if not term or (variant != "whole" and term == name):
                continue
            extra = ""
            if variant == "whole" and counts.get(term, 0) > 1:
                extra = "ambiguous"
            elif variant != "whole" and term in counts:
                extra = variant + "_collision"
            yield variant, (term,), handle, extra

    names = sorted({s.name for s in symbols.values()})
    for (path,) in empty:
        yield "file", (path,), "", ""
        yield "mixed", (path, *names[:3]), "", ""
    yield "multi", (*names[:3], symbols[min(handles)].file_path), "", ""


def measure(projects: dict[Path, set[str]]) -> dict[str, Counter[str]]:
    tokenize = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    totals: dict[str, Counter[str]] = defaultdict(Counter)
    for root, handles in projects.items():
        index = SymbolIndex(db_file_path(root), read_only=True)
        for group, terms, target, extra in probes(index, root, handles):
            start = process_time_ns()
            raw = orient_workspace(index, OrientRequest(terms), workspace_root=root)
            middle = process_time_ns()
            packed = compact(raw)
            end = process_time_ns()

            page = unpack(packed)
            assert encode(page) == raw
            ranked = {r["h"] for r in page["matches"]}
            weak = {r["h"] for r in page.get("weak", [])}
            if group in ("file", "mixed"):
                assert any(
                    page["files"][r["f"]] == terms[0] and r["d"] == 0 for r in page["file_matches"]
                )
            if group == "multi":
                assert any(page["files"][r["f"]] == terms[-1] for r in page["file_matches"])
            if group == "file":
                assert not ranked and not weak
            before, after = len(tokenize(raw)), len(tokenize(packed))
            assert after <= before and len(packed.encode()) <= len(raw.encode())
            scores = Counter(
                queries=1,
                changed=int(raw != packed),
                ranked=int(target in ranked),
                visible=int(target in ranked | weak),
                tokens=before,
                packed_tokens=after,
                size=len(raw.encode()),
                packed_size=len(packed.encode()),
                orient_ns=middle - start,
                compact_ns=end - middle,
                files=len(page.get("file_matches", [])),
                weak=len(weak),
                partial=int(not page["payload_complete"]),
            )
            totals[group].update(scores)
            if extra:
                totals[extra].update(scores)
    return totals


if __name__ == "__main__":
    projects: dict[Path, set[str]] = defaultdict(set)
    for fixture in sys.argv[1:]:
        with Path(fixture).open() as stream:
            for path, pair, *_ in map(json.loads, stream):
                projects[Path(path)].update(pair)
    print(json.dumps(measure(projects), indent=2))
