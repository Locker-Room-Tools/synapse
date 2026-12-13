"""The initial evidence must be identical and only the verification mode varies."""

import json
import os
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.trial73 import experiment, verification


def test_verification_uses_only_last_two_handles() -> None:
    case = dict(handles=["initial", "a", "b"])
    assert json.loads(verification(case, "full")) == dict(symbols=["a", "b"])
    assert json.loads(verification(case, "compact")) == dict(symbols=["a", "b"], mode="compact")


@pytest.mark.skipif("TRIAL73_INPUTS" not in os.environ, reason="requires frozen indexes")
def test_initial_and_verification() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, trial.count + 1):
            case = json.loads((Path(os.environ["TRIAL73_INPUTS"]) / str(task) / "case").read_text())
            arms = [trial.arm(session, task) for session in trial.sessions]
            assert arms[0] != arms[1] and arms[:2] == arms[2:][::-1]
            first, second = [trial.reply(case, a, task, "show", []) for a in arms[:2]]
            assert first == second
            assert [r["h"] for r in json.loads(first)["initial"]["symbols"]] == case["handles"][:-2]
            for arm in arms[:2]:
                check = json.loads(
                    trial.reply(case, arm, task, "inspect", [verification(case, arm)])
                )
                assert [r["h"] for r in check["symbols"]] == case["handles"][-2:]
                assert check["coverage"]["scope"].startswith("compact") == (arm == "compact")
