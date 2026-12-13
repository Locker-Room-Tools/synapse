"""Price automatic evidence on the original path misses and audit candidate lines."""

import json
import sys
from collections import Counter
from importlib import import_module
from pathlib import Path

from research.benchmarks.trial import wire
from research.benchmarks.trial64 import response
from research.navigation.fallback59 import locations
from synapse.core.navigation import estimate_tokens


def measure(requests: Path, capture: Path) -> Counter[str]:
    encode = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    cases = {}
    with requests.open() as stream:
        for root, handles, miss, tokens, _ in map(json.loads, stream):
            key = (Path(root).name, tuple(handles))
            assert key not in cases
            cases[key] = (root, miss, tokens)
    costs: Counter[str] = Counter()
    with capture.open() as stream:
        for row in map(json.loads, stream):
            key = (row["project"], tuple(row["handles"]))
            if key not in cases:
                continue
            root, miss, tokens = cases.pop(key)
            assert len(encode(row["full"])) == tokens
            case = dict(full=json.loads(row["full"]), root=root, question="")
            evidence = json.loads(response(case, "marked", 0, "show", []))["evidence"]
            if hint := evidence.get("candidate"):
                file = hint["file"]
                line = int(hint["src"].split("|", 1)[0])
                known = any([file, line] in hop for route in row["routes"] for hop in route)
                present = any((file, line) in sites for sites in locations(evidence))
                costs["on_route" if known else "outside_routes"] += 1
                if not present:
                    costs["new_on_route" if known else "new_outside_routes"] += 1
            page = json.loads(miss)
            assert page["status"] == "not-found"
            page.update(fallback=evidence, payload_complete=False)
            page["budget"].update(complete=False, estimated_tokens=0)
            page["budget"]["estimated_tokens"] = estimate_tokens(wire(page))
            assert len(wire(page)) <= page["budget"]["budget_tokens"] * 4
            costs.update(
                dict(
                    misses=1,
                    bare=len(encode(miss)),
                    full=tokens,
                    marked=len(encode(wire(evidence))),
                    combined=len(encode(wire(page))),
                )
            )
    assert not cases
    return costs


if __name__ == "__main__":
    traces, captures = map(Path, sys.argv[1:])
    totals: Counter[str] = Counter()
    for lang in ("go", "rust", "cs"):
        totals.update(measure(traces / f"requests-{lang}", captures / lang))
    print(wire(totals))
