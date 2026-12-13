"""Cycle 63 gateway invariants."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from research.benchmarks import trial63 as trial
from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load
from research.benchmarks.trial62 import blind, record
from synapse.core.navigation import estimate_tokens


def test_trials_replay_both_formats_and_check_sites(tmp_path: Path) -> None:
    meta = {"budget_tokens": 800, "estimated_tokens": 400, "complete": True}
    orient = wire(dict(matches=[dict(h="a", n="a", k="method", f=0, l=2)] * 4, budget=meta))
    inspection = wire(dict(symbols=[dict(src=dict(text="x", lines=[2, 2]))], budget=meta))
    for task in range(1, 7):
        folder = tmp_path / str(task)
        folder.mkdir()
        (folder / "case").write_text(
            wire(
                dict(
                    question="?",
                    orient=orient,
                    inspect=inspection,
                    orient_args=[],
                    inspect_args=[],
                    paths=[[[["a", 2]]]],
                )
            )
        )
        for session in trial.TRIAL.sessions:
            raw = record(tmp_path, session, task, "show", [], trial.TRIAL)
            data = json.loads(raw)["evidence"]
            arm = trial.TRIAL.arm(session, task)
            assert ("match_fields" in data) == (arm == "compact")
            assert ("2|x" in raw) == (arm == "numbered")
            if arm in ("compact", "numbered"):
                estimate = data["budget"]["estimated_tokens"]
                data["budget"]["estimated_tokens"] = 0
                assert estimate == estimate_tokens(wire(data))
            record(
                tmp_path, session, task, "answer", ['{"sites":[["a",2]],"fact":"ok"}'], trial.TRIAL
            )
    tokenizer = SimpleNamespace(get_encoding=lambda _: SimpleNamespace(encode_ordinary=list))
    with patch("research.benchmarks.trial62.import_module", return_value=tokenizer):
        blind(tmp_path, trial.TRIAL)
    records = load(tmp_path / "private.jsonl")
    assert len(records) == 24 and all(r["locations"] for r in records)


def test_manual_reads_are_identical() -> None:
    raw = '{"first":12,"lines":["abc"]}'
    with patch.object(trial, "request", return_value=raw):
        for arm in ("plain", "numbered", "normal", "compact"):
            assert trial.reply({}, arm, 1, "read", ["a", "12", "1"]) == raw


def test_qualified_names_only_for_same_file_collisions_with_space() -> None:
    from research.navigation.replay62 import unpack
    from research.navigation.replay63 import annotate

    page = wire(
        {
            "match_fields": ["h", "n", "f", "in"],
            "matches": [["x", "parse", 0], ["y", "parse", 1, 5]],
            "weak": [["z", "parse", 0]],
            "budget": {"budget_tokens": 800, "estimated_tokens": 40},
        }
    )
    names = {"x": "A.parse", "y": "B.parse", "z": "C.parse"}
    assert annotate(page, names, len(page)) == page
    decoded = unpack(annotate(page, names, 3200))
    assert decoded["matches"] == [
        {"h": "x", "n": "parse", "f": 0, "q": "A.parse"},
        {"h": "y", "n": "parse", "f": 1, "in": 5},
    ]
    assert decoded["weak"] == [{"h": "z", "n": "parse", "f": 0, "q": "C.parse"}]
