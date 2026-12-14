"""Check the frozen comparison uses identical starting information."""

import json
import os
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.trial import wire
from research.benchmarks.trial78 import experiment


@pytest.mark.skipif("TRIAL78_INPUTS" not in os.environ, reason="requires frozen indexes")
def test_only_declarations_and_estimate_change() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, trial.count + 1):
            case = json.loads((Path(os.environ["TRIAL78_INPUTS"]) / str(task) / "case").read_text())
            arms = [trial.arm(s, task) for s in trial.sessions]
            assert arms[0] != arms[1] and arms[:2] == arms[2:][::-1]
            assert trial.reply(case, arms[0], task, "show", []) == trial.reply(
                case, arms[1], task, "show", []
            )
            if not case["handles"]:
                continue
            args = [wire(dict(symbols=case["handles"]))]
            old, new = [
                json.loads(trial.reply(case, g, task, "inspect", args))
                for g in ("rc4", "candidate")
            ]
            assert len(wire(new)) <= 9600
            rows = [row for e in new["symbols"] for row in e.pop("declarations", [])]
            assert [r["l"] for r in rows] == {
                1: [80, 81],
                2: [14],
                3: [24, 25],
                4: [27],
                7: [13],
                8: [56, 57],
                9: [],
            }[task]
            new["budget"]["estimated_tokens"] = old["budget"]["estimated_tokens"]
            assert old == new
