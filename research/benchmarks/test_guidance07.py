"""Verify isolated client delivery, task controls and the blind replay before launch."""

import json
import os
import shutil
import subprocess
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path

import pytest

from research.benchmarks.guidance07 import GLOBAL, GUIDE, ORIGINAL, TASKS, experiment
from research.benchmarks.measure05 import measure
from research.benchmarks.measure68 import source_lines
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import blind, join, record
from research.benchmarks.trial71 import prepare


@pytest.mark.skipif(not shutil.which("codex"), reason="Codex CLI required for prompt probe")
@pytest.mark.parametrize("snippet", [GLOBAL, GLOBAL.replace(ORIGINAL, GUIDE)], ids=["a", "b"])
def test_prompt(tmp_path: Path, snippet: str) -> None:
    home = tmp_path / ".codex"
    home.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {"HOME": str(tmp_path), "CODEX_HOME": str(home), "PATH": os.environ["PATH"]}
    subprocess.run(["git", "init", "-q"], env=env, cwd=repo, check=True)
    (home / "AGENTS.md").write_text(snippet + "\n")
    raw = subprocess.check_output(
        ["codex", "debug", "prompt-input", "test"], env=env, cwd=repo, timeout=30
    )
    text = "\n".join(p.get("text", "") for m in json.loads(raw) for p in m.get("content", []))
    assert text.count(snippet) == 1
    assert (GUIDE if snippet == GLOBAL else ORIGINAL) not in text


def test_replay(tmp_path: Path) -> None:
    enc = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    base = tmp_path / "batch"
    prepare(base, json.loads(Path(os.environ["GUIDANCE05_ROOTS"]).read_text()), TASKS)
    with ExitStack() as stack:
        trial = experiment(stack)
        for i, (_, anchors, _, sites) in enumerate(TASKS, 1):
            assert "".join(trial.arm(s, i) for s in trial.sessions) == "ABBA"
            case = json.loads((base / str(i) / "case").read_text())
            a, b = [json.loads(trial.reply(case, arm, i, "show", [])) for arm in "AB"]
            if i == 1:
                for page, expected in ((a, 1783), (b, 1776)):
                    setup = {key: value for key, value in page.items() if key != "question"}
                    assert len(enc(wire(setup))) == expected
            assert a.pop("global_instructions") == GLOBAL
            assert b.pop("global_instructions") == GLOBAL.replace(ORIGINAL, GUIDE)
            assert a == b and len(a["tools"]) == 2
            assert ("initial" in a) == bool(anchors)
            assert "terms" not in a and "handles" not in a
            visible = source_lines(a.get("initial", {}))
            assert visible.intersection(sites) == set(sites[: {5: 2, 6: 1}.get(i, 0)])
            for s in trial.sessions:
                record(base, s, i, "show", [], trial)
                record(base, s, i, "orient", [wire(dict(terms=["main"]))], trial)
                record(base, s, i, "answer", [wire(dict(sites=sites, fact="pilot"))], trial)
                (base / str(i) / f"{s}.time").write_text("1 2\n3 4\n5 6\n")
        blind(base, trial)
        with (base / "scores.jsonl").open("w") as out:
            for line in (base / "judge.jsonl").read_text().splitlines():
                print(wire({"id": json.loads(line)["id"], "pass": True}), file=out)
        rows = [measure(base, r, TASKS) for r in join(base, trial)]
        assert len(rows) == 24
        assert all(r["locations"] and r["joint"] == (r["task"] == 5) for r in rows)
