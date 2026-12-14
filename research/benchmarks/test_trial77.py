"""Verify fixed assignments, matched starting evidence and actual MCP arity."""

import json
import os
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.trial import wire
from research.benchmarks.trial77 import experiment


def test_fixed_model_blocks() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, trial.count + 1):
            arms = [trial.arm(s, task) for s in trial.sessions]
            assert arms[0] != arms[1] and arms[:2] == arms[2:][::-1]
            assert arms[0] == ("rc4" if task % 2 else "candidate")


@pytest.mark.skipif("TRIAL77_INPUTS" not in os.environ, reason="requires frozen indexes")
def test_start_and_triple_contract() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, trial.count + 1):
            case = json.loads((Path(os.environ["TRIAL77_INPUTS"]) / str(task) / "case").read_text())
            old, new = [
                json.loads(trial.reply(case, g, task, "show", [])) for g in ("rc4", "candidate")
            ]
            tool = new["tools"][1]
            assert "mode=compact for 2-3 known symbols" in tool["description"]
            tool["description"] = tool["description"].replace(
                "2-3 known symbols", "exactly two known symbols"
            )
            assert old == new and "paths" not in old
            assert ("handles" in old) == (task <= 6)
            if task > 6:
                continue
            args = [wire(dict(symbols=case["handles"], mode="compact"))]
            before, after = [
                json.loads(trial.reply(case, g, task, "inspect", args))
                for g in ("rc4", "candidate")
            ]
            assert "error" in before
            assert after["coverage"]["scope"] == "compact-one-hop"
            assert [s["h"] for s in after["symbols"]] == case["handles"]
            assert all(s.get("src") for s in after["symbols"])
