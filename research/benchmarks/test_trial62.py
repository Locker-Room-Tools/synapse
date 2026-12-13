"""Codex trial isolation, accounting and projection checks."""

import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from research.benchmarks import trial62 as trial
from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load, save


def test_numbering_preserves_blank_lines_and_budget_falls_back() -> None:
    data = {
        "budget": {"budget_tokens": 200},
        "symbols": [{"src": {"lines": [9, 11], "text": "a\n\nb"}}],
    }
    assert json.loads(trial.numbered(wire(data)))["symbols"][0]["src"]["text"] == "9|a\n10|\n11|b"
    raw = wire(data).replace("200", "22")
    assert trial.numbered(raw) == raw
    read = trial.numbered('{"first":17,"lines":["x",""]}')
    assert json.loads(read)["lines"] == ["17|x", "18|"]


def test_trial_prevents_crossovers_and_blinds_before_join(tmp_path: Path) -> None:
    for task in range(1, 9):
        folder = tmp_path / str(task)
        folder.mkdir()
        (folder / "case").write_text(wire(dict(paths=[[[["a", 7]]]], question="q")))
        assert Counter(trial.assignment(s, task) for s in trial.SESSIONS) == dict(
            plain=2, numbered=2, normal=2, compact=2
        )
    with pytest.raises(ValueError):
        trial.record(tmp_path, "a", 1, "answer", [])
    tokenizer = SimpleNamespace(get_encoding=lambda _: SimpleNamespace(encode_ordinary=str.encode))
    with (
        patch.object(trial, "response", return_value='{"question":"q"}'),
        patch.object(trial, "import_module", return_value=tokenizer),
    ):
        for session in trial.SESSIONS:
            for task in range(1, 9):
                trial.record(tmp_path, session, task, "show", [])
                trial.record(
                    tmp_path, session, task, "answer", ['{"sites":[["a",7]],"fact":"short"}']
                )
        with pytest.raises(ValueError):
            trial.record(tmp_path, "a", 1, "show", [])
        with (
            patch.object(trial, "response", return_value='{"question":"changed"}'),
            pytest.raises(ValueError, match="Changed reply"),
        ):
            trial.blind(tmp_path)
        assert not (tmp_path / "judge.jsonl").exists()
        trial.blind(tmp_path)
    packets = load(tmp_path / "judge.jsonl")
    assert len(packets) == 64 and all(set(p) == {"id", "key", "question", "fact"} for p in packets)
    scores = [{"id": p["id"], "pass": True} for p in reversed(packets)]
    path = tmp_path / "scores.jsonl"
    save(path, scores)
    records = trial.join(tmp_path)
    assert sum(r["locations"] for r in records) == 32
    assert all(
        r["behavior"] and r["replies"] == 16 and r["actions"] == {"show": 1} for r in records
    )
    with path.open("a") as stream:
        print(wire(scores[0]), file=stream)
    with pytest.raises(ValueError, match="one boolean"):
        trial.join(tmp_path)
