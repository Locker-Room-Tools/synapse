"""Check fixed assignments and the single instruction difference."""

import json
import os
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.trial76 import HINT, ORIGINAL, experiment


def test_fixed_blocks() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, trial.count + 1):
            arms = [trial.arm(session, task) for session in trial.sessions]
            assert arms == (
                ["base", "hint", "hint", "base"] if task % 2 else ["hint", "base", "base", "hint"]
            )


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
