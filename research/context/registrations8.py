"""Cross-check opt-in DI navigation against the offline TypeScript inventory."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter

from synapse.core.index import SymbolIndex
from synapse.core.models import SymbolKind
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_path


def audit(root: Path, manifest: Path) -> None:
    labels = json.loads(manifest.read_text())["rows"]
    expected: Counter[tuple[str, str, str]] = Counter()
    anchors: dict[str, str] = {}
    index = SymbolIndex(db_path(root))
    with index.read_session() as reads:
        for label in labels:
            if not label["confirmed"]:
                continue
            token = label["service"].split(" ", 1)[0]
            path, line = token.rsplit(":", 1)
            expected[token, label["callSite"], label["classSite"]] += 1
            if token not in anchors:
                candidates = [
                    symbol
                    for symbol in reads.list_symbols_for_file(path)
                    if symbol.start_line == int(line)
                    and symbol.kind in (SymbolKind.CONSTANT, SymbolKind.VARIABLE)
                ]
                if len(candidates) == 1:
                    anchors[token] = candidates[0].id
    observed: Counter[tuple[str, str, str]] = Counter()
    statuses: Counter[str] = Counter()
    costs: list[float] = []
    for token, key in sorted(anchors.items()):
        start = perf_counter()
        request = InspectRequest((key,), mode="di")
        response = json.loads(inspect_symbols(index, request, workspace_root=root))
        costs.append((perf_counter() - start) * 1000)
        statuses[response["status"]] += 1
        for row in response["candidates"]:
            declaration = ":".join(map(str, row["declaration"]))
            observed[token, f"{row['file']}:{row['line']}", declaration] += 1
    print(f"{len(anchors)} tokens, {expected.total()} sites, {observed.total()} returned")
    print(statuses, f"Median {median(costs):.1f} ms")
    if extra := observed - expected:
        raise ValueError(f"Unexpected binding(s) {extra}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    audit(args.root.resolve(), args.manifest)
