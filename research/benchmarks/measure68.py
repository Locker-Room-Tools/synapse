"""Attribute exchange cost and warm service time to verified trial 68 traces."""

import json
import sys
from collections import Counter
from importlib import import_module
from pathlib import Path
from statistics import median

from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load
from research.benchmarks.trial62 import Row
from research.benchmarks.trial68 import TASKS
from research.navigation.fallback59 import Location, locations


def source_lines(page: Row) -> set[Location]:
    """Count physical source shown, excluding declarations and relation pointers."""
    if "first" in page:
        return {(page["file"], page["first"] + i) for i in range(len(page["lines"]))}
    text, _ = locations(page)
    for entry in page.get("continuations", []):
        first, last = entry["lines"]
        text.update((page["files"][entry["f"]], i) for i in range(first, last + 1))
    if window := page.get("window"):
        first, last = window["lines"]
        text.update((window["file"], i) for i in range(first, last + 1))
    return text


def measure(log: list[Row], task: int, runs: list[Row]) -> Row:
    tokenize = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary

    def cost(value: object) -> int:
        return len(tokenize(wire(value)))

    project, _, _, sites = TASKS[task - 1]
    seen: set[Location] = set()
    first = None
    totals: Counter[str] = Counter()
    for i, entry in enumerate(log[:-1], 1):
        action = entry["action"]
        page = json.loads(entry["reply"])
        amount = len(tokenize(entry["reply"]))
        if action == "show":
            totals["schema"] = cost(page["tools"])
            totals["instructions"] = cost(page["instructions"])
            totals["orientation"] = cost(page["evidence"])
            totals["question_frame"] = (
                amount - totals["schema"] - totals["instructions"] - totals["orientation"]
            )
        elif action == "inspect":
            mode = json.loads(entry["args"][0]).get("mode", "default")
            totals[mode] += amount
            totals[mode + "_calls"] += 1
        else:
            totals[action] += amount
            totals[action + "_calls"] += 1
        visible = source_lines(page)
        totals["repeated_lines"] += len(visible & seen)
        seen.update(visible)
        if first is None and (
            visible.intersection(sites) if sites else page.get("status") == "not-found"
        ):
            first = i
    assert {run["run"] for run in runs} == set(range(1, 6)) and len(runs) == 5
    assert all(len(run["ns"]) == len(log) - 1 for run in runs)

    def duration(col: int, stop: int | None = None) -> float:
        return float(median(sum(pair[col] for pair in run["ns"][:stop]) for run in runs)) / 1e6

    return dict(
        project=project,
        **totals,
        source_sites=len(seen.intersection(sites)),
        first=first,
        first_ms=duration(0, first) if first else None,
        wall_ms=duration(0),
        cpu_ms=duration(1),
    )


def main() -> None:
    base, joined, timings = map(Path, sys.argv[1:])
    runs = load(timings)
    for row in load(joined):
        task, session = row["task"], row["session"]
        samples = [r for r in runs if (r["task"], r["session"]) == (task, session)]
        assert all(r["arm"] == row["arm"] for r in samples)
        metrics = measure(load(base / str(task) / session), task, samples)
        print(wire({**row, **metrics}))


if __name__ == "__main__":
    main()
