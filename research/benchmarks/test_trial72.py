"""Keep the starting question independent of arm assignment and count actual batches."""

import json
import os
from contextlib import ExitStack
from typing import Any

import pytest

from research.benchmarks.trial import wire
from research.benchmarks.trial72 import experiment, usage


def test_usage_separates_setup_batches_and_references() -> None:
    log: list[dict[str, Any]] = [
        dict(action="show"),
        dict(action="orient"),
        dict(
            action="inspect",
            args=[wire(dict(symbols=["a", "b", "c"]))],
            reply=wire(
                dict(
                    symbols=[
                        dict(siblings=[]),
                        dict(siblings={"from": 0}),
                        dict(siblings={"from": 0}),
                    ]
                )
            ),
        ),
        dict(action="answer"),
    ]
    assert usage(log) == dict(calls=2, batches=1, shared=1, references=2)
    with pytest.raises(ValueError):
        usage(log[:1] + log[2:])


@pytest.mark.skipif("RC4_SRC" not in os.environ, reason="requires RC5 source for comparison")
def test_start_without_search_terms_or_handles() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, trial.count + 1):
            arms = [trial.arm(s, task) for s in trial.sessions]
            assert arms[0] != arms[1] and arms[:2] == arms[2:][::-1]
        case = dict(question="?", terms=["secret"], paths=["private"])
        pages = [json.loads(trial.reply(case, arm, 1, "show", [])) for arm in ("rc5", "shared")]
        for page in pages:
            assert set(page) == {"instructions", "question", "tools"} and page["question"] == "?"
            assert len(page["tools"]) == 2
        assert pages[0]["instructions"] == pages[1]["instructions"]
        assert pages[0]["tools"] != pages[1]["tools"]
