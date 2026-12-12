"""Measure inspection evidence and wire cost on the pinned Synapse workload."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, get_args

from research.engine.replay import requests
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectFocus, inspect_symbols
from synapse.core.workspace import db_path


def evidence(item: dict[str, Any]) -> Counter[str]:
    first, last = item.get("src", {}).get("lines", (1, 0))

    def sites(key: str) -> int:
        return sum(len(row[4]) for row in item.get(key, ()))

    return Counter(
        source=last - first + 1,
        callers=sites("callers"),
        callees=sites("callees"),
        impact=sites("callers") + sites("refs_in"),
        structure=len(item.get("children", ())) + len(item.get("siblings", ())),
        relations=sum(sites(key) for key in ("callers", "callees", "refs_in", "refs_out")),
    )


def compare(root: Path, database: Path) -> None:
    index = SymbolIndex(database)
    with closing(sqlite3.connect(database)) as db:
        imports = {row[0] for row in db.execute("SELECT handle FROM symbols WHERE kind='import'")}
    totals: dict[tuple[int, str], Counter[str]] = {}
    for _, request in requests(database):
        size = len(request.symbols)
        if size not in (1, 3):
            continue
        baseline: dict[str, Counter[str]] = {}
        for focus in get_args(InspectFocus):
            wire = inspect_symbols(index, replace(request, focus=focus), workspace_root=root)
            if len(wire) > 4 * request.token_budget:
                raise ValueError("Wire budget exceeded")
            items = {s["h"]: s for s in json.loads(wire).get("symbols", [])}
            counts = totals.setdefault((size, focus), Counter())
            counts.update(requests=1, characters=len(wire))
            for handle in request.symbols:
                item = items.get(handle, {})
                current = evidence(item)
                current["imports"] = sum(peer["h"] in imports for peer in item.get("siblings", ()))
                current["structure"] -= current["imports"]
                counts.update(current)
                if handle not in items:
                    counts["missing"] += 1
                if focus == "default":
                    baseline[handle] = current
                else:
                    delta = current[focus] - baseline[handle][focus]
                    counts["gains"] += int(delta > 0)
                    counts["losses"] += int(delta < 0)
    for (size, focus), counts in totals.items():
        print(json.dumps({"size": size, "focus": focus, **counts}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    root = parser.parse_args().workspace.resolve(strict=True)
    with TemporaryDirectory() as temp:
        snapshot = Path(temp) / "snapshot.sqlite"
        with (
            closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as source,
            closing(sqlite3.connect(snapshot)) as backup,
        ):
            source.backup(backup)
        compare(root, snapshot)


if __name__ == "__main__":
    main()
