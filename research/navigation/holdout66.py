"""Check the frozen cycle 65 filter against independent Roslyn routes."""

import json
import sys
from collections import Counter
from pathlib import Path

from research.navigation.capture59 import routes
from research.navigation.flows52 import tasks
from research.navigation.hints65 import classify
from research.navigation.misses56 import load_replay
from synapse.core.index import INDEX_WRITER_CONTRACT_VERSION
from synapse.core.navigation import InspectRequest, inspect_symbols


def audit(root: Path, sites: Path) -> Counter[str]:
    index, evidence, graph, keys = load_replay(
        root, sites, "csharp", {"writer": INDEX_WRITER_CONTRACT_VERSION}
    )
    counts: Counter[str] = Counter()
    for pair in tasks(graph, None):
        counts["pairs"] += 1
        if not all(n in keys for n in pair):
            counts["unmapped"] += 1
            continue
        handles = tuple(evidence.nodes[keys[n]]["handle"] for n in pair)
        path = inspect_symbols(index, InspectRequest(handles, mode="path"), workspace_root=root)
        if json.loads(path)["status"] != "not-found":
            continue
        counts["misses"] += 1
        raw = inspect_symbols(index, InspectRequest(handles), workspace_root=root)
        full = json.loads(raw)
        if len(full.get("symbols", [])) != 2:
            counts["insufficient"] += 1
            continue
        proposal = classify(root, full)
        if proposal:
            reason, coord = proposal
            if reason == "supported":
                print(
                    json.dumps(
                        dict(
                            project=root.name,
                            handles=handles,
                            full=raw,
                            routes=list(routes(graph, pair)),
                        )
                    )
                )
            on = any(coord in hop for route in routes(graph, pair) for hop in route)
            counts[reason + ("-on" if on else "-outside")] += 1
    return counts


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))), file=sys.stderr)
