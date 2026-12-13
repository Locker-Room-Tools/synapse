"""Audit a frozen candidate before consulting compiler routes."""

import json
import sys
from collections import Counter
from pathlib import Path

from research.benchmarks.follow60 import initial
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row
from research.benchmarks.trial64 import hint
from research.navigation.fallback59 import locations
from synapse.core.index import symbol_handle
from synapse.core.models import Symbol


def reason(full: Row, owner: Symbol, caller: str, direct: bool) -> str:
    """Classify a proposal using only visible call groups and the candidate owner."""
    start, end = full["symbols"]
    outgoing = [(g[0], g[1].replace("::", ".")) for g in start.get("callees", []) if g[1]]
    names = {q.rsplit(".", 1)[-1] for _, q in outgoing}
    callers = [g[1] for g in end.get("callers", [])]
    if callers.count(caller) > 1 or sum(name in names for name in callers) > 1:
        return "competing"
    left = [(h, q) for h, q in outgoing if q.rsplit(".", 1)[-1] == owner.name]
    handle = symbol_handle(owner.id)
    if any(h and h != handle for h, _ in left):
        return "conflicting"
    if direct:
        return "direct"
    if any(
        full["files"][site[0]] == owner.file_path
        and site[1] is not None
        and owner.start_line <= site[1] <= owner.end_line
        for site in end.get("hypotheses", [])
    ):
        return "shorter-lead"
    qualified = "." + (owner.qualified_name or "").replace("::", ".")
    if any(h == handle or (not h and "." in q and qualified.endswith("." + q)) for h, q in left):
        return "supported"
    return "bare-name"


def classify(root: Path, full: Row) -> tuple[str, tuple[str, int]] | None:
    labels = []

    def observe(owner: Symbol, name: str, direct: bool) -> None:
        labels.append(reason(full, owner, name, direct))

    site = hint(root, full, observe=observe)
    if not site:
        return None
    page = initial(full, "both")
    if len(wire(dict(page, candidate=site))) > 9600:
        return None
    coord = site["file"], int(site["src"].split("|", 1)[0])
    (label,) = labels
    if label == "supported" and any(coord in group for group in locations(page)):
        label = "already-visible"
    return label, coord


def audit(requests: Path, captures: Path) -> Counter[str]:
    counts: Counter[str] = Counter()
    for lang in ("go", "rust", "cs"):
        with (requests / f"requests-{lang}").open() as stream:
            roots = {
                (Path(root).name, tuple(handles)): Path(root)
                for root, handles, *_ in map(json.loads, stream)
            }
        projects = {p.name: p for p in roots.values()}
        with (captures / lang).open() as stream:
            for row in map(json.loads, stream):
                key = row["project"], tuple(row["handles"])
                prefix = "" if key in roots else "extra-"
                root = roots.pop(key, projects[key[0]])
                counts[prefix + "requests"] += 1
                proposal = classify(root, json.loads(row["full"]))
                if proposal:
                    label, coord = proposal
                    on = any(list(coord) in hop for path in row["routes"] for hop in path)
                    counts[prefix + label + ("-on" if on else "-outside")] += 1
                    if not on:
                        counts[prefix + row["project"]] += 1
        assert not roots
    return counts


if __name__ == "__main__":
    print(wire(audit(*map(Path, sys.argv[1:]))))
