"""Check randomized assignments and the single instruction difference."""

import json
import os
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.trial76 import (
    HINT,
    ORIGINAL,
    SEED,
    TASKS,
    experiment,
    randomization_test,
    schedule,
)


def test_randomized_blocks() -> None:
    plan = schedule(SEED)
    assert plan == schedule(SEED) != schedule(SEED + 1)
    for left, right in ("ab", "cd"):
        a, b = plan[left], plan[right]
        assert sorted(i for i, _ in a) == list(range(1, len(TASKS) + 1))
        assert all(i == j and x != y for (i, x), (j, y) in zip(a, b, strict=True))
        for lo, hi in ((1, 6), (7, 8), (9, 12)):
            assert sum(g == "hint" for i, g in a if lo <= i <= hi) == (hi - lo + 1) // 2


@pytest.mark.skipif("TRIAL76_INPUTS" not in os.environ, reason="requires frozen indexes")
def test_only_guidance_changes() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, trial.count + 1):
            case = json.loads((Path(os.environ["TRIAL76_INPUTS"]) / str(task) / "case").read_text())
            pages = [json.loads(trial.reply(case, g, task, "show", [])) for g in ("base", "hint")]
            desc = pages[1]["tools"][1]
            assert HINT in desc["description"]
            desc["description"] = desc["description"].replace(HINT, ORIGINAL)
            assert pages[0] == pages[1]
            assert ("initial" in pages[0]) == (task <= 8)
            assert "paths" not in pages[0]


def test_conditional_randomization_counts_every_allowed_assignment() -> None:
    rows = [
        dict(session=s, task=i, arm=g, requests=0, replies=int(g == "hint"), answer=0)
        for s, tasks in schedule(SEED).items()
        for i, g in tasks
    ]
    assert randomization_test(rows) == (24, 2, 57600)
    for row in rows:
        row["replies"] = 1
    assert randomization_test(rows) == (0, 57600, 57600)
    with pytest.raises(ValueError, match="one observation"):
        randomization_test(rows[:-1])
