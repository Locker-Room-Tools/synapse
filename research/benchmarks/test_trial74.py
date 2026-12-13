"""Verify the single-sentence treatment on both types of question."""

import json
import os
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.trial74 import HINT, ORIGINAL, experiment


def test_only_the_inspect_hint_changes() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, trial.count + 1):
            arms = [trial.arm(s, task) for s in trial.sessions]
            assert arms[0] != arms[1] and arms[:2] == arms[2:][::-1]


@pytest.mark.skipif("TRIAL74_INPUTS" not in os.environ, reason="requires frozen indexes")
def test_choice_inputs() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for i in range(1, trial.count + 1):
            case = json.loads((Path(os.environ["TRIAL74_INPUTS"]) / str(i) / "case").read_text())
            before, after = [trial.reply(case, a, i, "show", []) for a in ("base", "hint")]
            assert HINT in after and after.replace(HINT, ORIGINAL) == before
            setup = json.loads(before)
            assert [r["h"] for r in setup["initial"]["symbols"]] == case["handles"][:-2]
            assert setup["follow_up_handles"] == case["handles"][-2:]


@pytest.mark.skipif("TRIAL74_RANK" not in os.environ, reason="requires both source trees")
def test_ranking_only_changes_evidence() -> None:
    from research.benchmarks import rank74

    with ExitStack() as stack:
        trial = rank74.experiment(stack)
        for task in range(1, trial.count + 1):
            case = json.loads((Path(os.environ["TRIAL74_RANK"]) / str(task) / "case").read_text())
            pages = [
                json.loads(trial.reply(case, a, task, "show", [])) for a in ("rc4", "candidate")
            ]
            old, new = [p.pop("evidence") for p in pages]
            assert pages[0] == pages[1]
            assert (
                old["match_fields"][:6] == new["match_fields"][:6] == ["h", "n", "k", "f", "l", "m"]
            )
            exact = {r[0] for r in old["matches"] + old.get("weak", []) if r[5] == "exact"}
            rows = new["matches"] + new.get("weak", [])
            assert exact <= {r[0] for r in rows}
            assert new["coverage"]["returned"] == len(rows)
            if task == 4:
                assert {68, 155} <= {r[4] for r in new["matches"] if r[1] == "GetYearMonthDay"}
                assert any(r[1] == "FromNanoseconds" and r[4] == 1155 for r in new["weak"])
                assert new["budget"]["dropped"] == {"weak": 6}
