"""Check both snapshots, the known cfg failure and blind transcript replay."""

import json
import os
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.native09 import TASKS, experiment
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import blind, record
from research.benchmarks.trial71 import prepare


@pytest.mark.skipif("NATIVE09_INDEXES" not in os.environ, reason="needs frozen Rust snapshots")
def test_paired_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = tmp_path / "pilot"
    folder = Path(os.environ["NATIVE09_INDEXES"])
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(folder / "structural"))
    prepare(base, json.loads((folder / "roots.json").read_text()), TASKS)
    with ExitStack() as stack:
        trial = experiment(stack)
        for task, (_, _, _, sites) in enumerate(TASKS, 1):
            setups = []
            for session in trial.sessions:
                show = record(base, session, task, "show", [], trial)
                setups.append(show)
                params = wire(dict(symbols=json.loads(show)["handles"], mode="path"))
                page = json.loads(record(base, session, task, "inspect", [params], trial))
                if trial.arm(session, task) == "structural":
                    assert page["status"] == "not-found"
                else:
                    expected = [n for _, n in sites] if task != 4 else [689, 80]
                    assert [s["line"] for s in page["hops"]] == expected
                record(
                    base, session, task, "answer", [wire(dict(fact="pilot", sites=sites))], trial
                )
            assert setups[0] == setups[1]
        blind(base, trial)
