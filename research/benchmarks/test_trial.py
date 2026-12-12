import json
from pathlib import Path
from typing import Any

import pytest

from research.benchmarks import trial


def test_trial_metrics_include_unsuccessful_calls_and_stop_at_one_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def orient(**kwargs: Any) -> str:
        assert kwargs == {"workspace_path": str(tmp_path), "terms": ["α"]}
        return '{"matches":[]}'

    monkeypatch.setattr(trial, "synapse_orient", orient)
    log = tmp_path / "session"
    first = {"terms": ["α"]}
    output = trial.record(tmp_path, log, "orient", first)
    with pytest.raises(ValueError, match="Incomplete"):
        trial.summarize(log, "link", len)
    invalid = {"workspace_path": "elsewhere"}
    error = trial.record(tmp_path, log, "inspect", invalid)
    assert "error" in json.loads(error)
    trial.record(tmp_path, log, "answer", {"text": "Unsure"})
    cost = trial.summarize(log, "link", len)
    assert cost["calls"] == 2
    assert cost["arguments"] == len(trial.wire(first)) + len(trial.wire(invalid))
    assert cost["responses"] == len(output) + len(error)
    assert cost["answer"] == 6 and cost["prompt"] == len(trial.prompt("link"))
    trial.record(tmp_path, log, "answer", {"text": "Later"})
    with pytest.raises(ValueError, match="duplicate"):
        trial.summarize(log, "link", len)


def test_orientation_is_required(tmp_path: Path) -> None:
    log = tmp_path / "session"
    trial.record(tmp_path, log, "inspect", {"unsupported": True})
    trial.record(tmp_path, log, "answer", {"text": "Done"})
    with pytest.raises(ValueError, match="Incomplete"):
        trial.summarize(log, "link", len)


def test_blind_output_omits_session_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = tmp_path / "secret-arm"
    monkeypatch.setattr(trial, "synapse_orient", lambda **kwargs: '{"hidden":"marker"}')
    trial.record(tmp_path, log, "orient", {"terms": ["links"]})
    trial.record(tmp_path, log, "answer", {"text": "Answer"})
    monkeypatch.setattr("sys.argv", ["trial", str(tmp_path), str(log), "link", "blind"])
    trial.main()
    assert json.loads(capsys.readouterr().out) == {
        "question": trial.TASKS["link"],
        "answer": "Answer",
    }


@pytest.mark.parametrize(
    ("enabled", "params", "expected"),
    [
        (True, {"mode": "path"}, {"mode": "path", "focus": "source"}),
        (True, {"mode": "path", "focus": "impact"}, {"mode": "path", "focus": "impact"}),
        (True, {}, {}),
        (False, {"mode": "path"}, {"mode": "path"}),
    ],
)
def test_path_source_arm_logs_the_actual_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    enabled: bool,
    params: dict[str, str],
    expected: dict[str, str],
) -> None:
    log = tmp_path / "session"
    flags = ["--path-source"] if enabled else []
    argv = ["trial", *flags, str(tmp_path), str(log), "link", "inspect", json.dumps(params)]
    monkeypatch.setattr("sys.argv", argv)
    monkeypatch.setattr(trial, "synapse_inspect", lambda **kwargs: json.dumps(kwargs))
    trial.main()
    event = json.loads(log.read_text())
    assert event["args"] == expected
    assert json.loads(event["output"]) == {"workspace_path": str(tmp_path), **expected}


def test_branch_questions_have_blind_keys() -> None:
    tasks = {name for name in trial.TASKS if name.startswith(("py_", "ts_"))}
    for cycle, count in [(8, 3), (10, 2)]:
        key = Path(__file__).with_name(f"TRIAL{cycle}_KEY.md").read_text(encoding="utf-8")
        headings = {line[3:] for line in key.splitlines() if line.startswith("## ")}
        for prefix in ("py_", "ts_"):
            covered = {name for name in headings if name.startswith(prefix)}
            assert len(covered) == count
            assert covered <= tasks
            tasks -= covered
    assert not tasks
