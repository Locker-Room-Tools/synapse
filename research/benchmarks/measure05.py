"""Audit exposure and cost only after the cycle 5 blind join."""

import json
import sys
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path

from research.benchmarks.guidance05 import TASKS, experiment
from research.benchmarks.measure68 import source_lines
from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load
from research.benchmarks.trial62 import Row, join
from research.benchmarks.trial71 import Questions


def measure(base: Path, row: Row, tasks: Questions = TASKS) -> Row:
    task, session = row["task"], row["session"]
    root = base / str(task)
    log = load(root / session)
    times = [
        list(map(int, line.split())) for line in (root / f"{session}.time").read_text().splitlines()
    ]
    assert len(times) == len(log)
    tokenize = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    setup = len(tokenize(log[0]["reply"]))
    target = set(tasks[task - 1][3])
    seen: set[tuple[str, int]] = set()
    first = None
    repeated = rejected = after = windows = continuations = 0
    trace = []
    requests = []
    for i, entry in enumerate(log[:-1]):
        page = json.loads(entry["reply"])
        if target <= seen:
            after += 1
        if entry["action"] == "show":
            page = page.get("initial", {})
        else:
            label = entry["action"]
            requests.append(wire([label, *entry["args"]]))
            if label == "inspect":
                args = json.loads(entry["args"][0])
                label = args.get("mode", "default")
                if "line" in args:
                    label += "@" + str(args["line"])
                if any(h.startswith("c_") for h in args.get("symbols", [])):
                    label = "next"
            if "error" in page or any(k.endswith("_rejected") and v for k, v in page.items()):
                rejected += 1
                label += "!"
            trace.append(label)
        lines = source_lines(page)
        if snippet := page.get("snippet"):
            for name in ("header", "call"):
                if part := snippet.get(name):
                    start, end = part["lines"]
                    lines.update((snippet["file"], n) for n in range(start, end + 1))
        if lines & target and first is None:
            first = (times[i][1] - times[0][0]) / 1e9
        if "window" in page and lines & (target - seen):
            windows += 1
        if page.get("continuations"):
            continuations += 1
        repeated += len(seen & lines)
        seen.update(lines)
    return dict(
        **row,
        setup=setup,
        evidence=row["replies"] - setup,
        total=row["requests"] + row["replies"] + row["answer"],
        calls=len(trace),
        tool_requests=sum(len(tokenize(r)) for r in requests),
        duplicate_requests=len(requests) - len(set(requests)),
        trace=trace,
        rejected=rejected,
        repeated=repeated,
        after=after,
        windows=windows,
        continuations=continuations,
        visible=len(seen & target),
        first=first,
        seconds=(times[-1][1] - times[0][0]) / 1e9,
        joint=row["behavior"] and row["locations"] and target <= seen,
    )


if __name__ == "__main__":
    with ExitStack() as stack:
        trial = experiment(stack)
        for folder in map(Path, sys.argv[1:]):
            for result in join(folder, trial):
                print(wire(dict(model=folder.name, **measure(folder, result))))
