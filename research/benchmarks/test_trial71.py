"""Reproduce the assignment and initial payload checks on frozen workspaces."""

import json
import os
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.trial71 import TASKS, experiment
from research.navigation.overlap70 import restore_siblings


def test_reversed_assignment() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, trial.count + 1):
            arms = [trial.arm(session, task) for session in trial.sessions]
            assert arms[0] != arms[1] and arms[:2] == arms[2:][::-1]


@pytest.mark.skipif("TRIAL71_INPUTS" not in os.environ, reason="requires frozen indexes and RC5")
def test_initial_evidence() -> None:
    base = Path(os.environ["TRIAL71_INPUTS"])
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, len(TASKS) + 1):
            case = json.loads((base / str(task) / "case").read_text())
            before, after = [
                json.loads(trial.reply(case, arm, task, "show", [])) for arm in ("rc5", "shared")
            ]
            for setup in (before, after):
                assert set(setup) == {"instructions", "tools", "question", "evidence"}
                assert len(setup["tools"]) == 2 and setup["question"] == case["question"]
            assert before["instructions"] == after["instructions"]
            assert before["tools"] != after["tools"]
            control, candidate = before["evidence"], after["evidence"]
            assert [s["h"] for s in candidate["symbols"]] == case["handles"]
            if task == 8:
                assert candidate == control
            else:
                assert candidate["symbols"][-1]["siblings"] == {"from": int(task in (2, 5))}
                restore_siblings(candidate)
                candidate["budget"]["estimated_tokens"] = control["budget"]["estimated_tokens"]
                assert candidate == control
