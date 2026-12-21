"""Check assignment, real schema ablation and the frozen visibility controls."""

import json
import os
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path

import pytest

from research.benchmarks.guidance05 import GUIDE, ORIGINAL, TASKS, experiment
from research.benchmarks.measure05 import measure
from research.benchmarks.measure68 import source_lines
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import blind, join, record
from research.benchmarks.trial71 import prepare


def test_fixed_pairs() -> None:
    with ExitStack() as stack:
        trial = experiment(stack)
        for i in range(1, trial.count + 1):
            arms = "".join(trial.arm(s, i) for s in trial.sessions)
            assert arms == ("ACCA" if i % 2 else "CAAC")


@pytest.mark.skipif("GUIDANCE05_ROOTS" not in os.environ, reason="requires pinned fixtures")
def test_frozen_gateway(tmp_path: Path) -> None:
    enc = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    base = tmp_path / "pilot"
    prepare(base, json.loads(Path(os.environ["GUIDANCE05_ROOTS"]).read_text()), TASKS)
    with ExitStack() as stack:
        trial = experiment(stack)
        for i, (_, anchors, _, sites) in enumerate(TASKS, 1):
            case = json.loads((base / str(i) / "case").read_text())
            a, c = [trial.reply(case, arm, i, "show", []) for arm in "AC"]
            assert c.count(GUIDE) == 1 and c.replace(GUIDE, ORIGINAL) == a
            page = json.loads(a)
            assert ("initial" in page) == bool(anchors)
            assert "handles" not in page and "terms" not in page
            if i == 1:
                for raw in (a, c):
                    setup = json.loads(raw)
                    del setup["question"]
                    cost = len(enc(wire(setup)))
                    print("Setup", cost)
                    assert cost == (1394 if raw == a else 1398)
            if anchors:
                initial = page["initial"]
                assert [s["h"] for s in initial["symbols"]] == case["handles"]
                if i == 6:
                    assert set(sites) <= source_lines(initial)
                else:
                    assert not source_lines(initial).intersection(sites)
                    assert initial["symbols"][0]["src"]["next"]
                    params = wire(dict(symbols=case["handles"], line=sites[0 if i == 4 else 1][1]))
                    windows = [trial.reply(case, arm, i, "inspect", [params]) for arm in "AC"]
                    assert windows[0] == windows[1]
                    assert set(sites) <= source_lines(json.loads(windows[0]))
            for session in trial.sessions:
                record(base, session, i, "show", [], trial)
                record(base, session, i, "orient", [wire(dict(terms=["main"]))], trial)
                record(base, session, i, "answer", [wire(dict(sites=sites, fact="pilot"))], trial)
        blind(base, trial)
        with (base / "scores.jsonl").open("w") as out:
            for row in (base / "judge.jsonl").read_text().splitlines():
                print(wire({"id": json.loads(row)["id"], "pass": True}), file=out)
        rows = join(base, trial)
        assert len(rows) == 24 and all(r["locations"] and not r["errors"] for r in rows)


@pytest.mark.skipif("GUIDANCE05_ROOTS" not in os.environ, reason="requires pinned fixtures")
def test_targeted_and_sequential_source(tmp_path: Path) -> None:
    """Compare just the next evidence call for the same truncated symbol."""
    enc = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    probes = ((1, 1377, 1466, 2), (3, 213, 327, 2), (4, 127, 213, 2), (5, 99, 175, 3))
    tasks = []
    for task, start, _, count in probes:
        name, _, question, sites = TASKS[task - 1]
        tasks.append((name, ((sites[0][0], start),), question, sites[:count]))
    folder = tmp_path / "probes"
    prepare(folder, json.loads(Path(os.environ["GUIDANCE05_ROOTS"]).read_text()), tuple(tasks))
    with ExitStack() as stack:
        trial = experiment(stack)
        for k, (task, _, line, _) in enumerate(probes, 1):
            case = json.loads((folder / str(k) / "case").read_text())
            target = set(tasks[k - 1][3])
            initial = json.loads(trial.reply(case, "A", task, "show", []))["initial"]
            assert not target & source_lines(initial)
            token = initial["symbols"][0]["src"]["next"]
            costs = []
            for params in (dict(symbols=case["handles"], line=line), dict(symbols=[token])):
                args = wire(params)
                a, c = [trial.reply(case, arm, task, "inspect", [args]) for arm in "AC"]
                assert a == c and target <= source_lines(json.loads(a))
                costs.append(len(enc(wire(["inspect", args]))) + len(enc(a)))
            print("Targeted and sequential", task, *costs)
            assert costs[0] < costs[1]


@pytest.mark.skipif("GUIDANCE05_ROOTS" not in os.environ, reason="requires token counter")
def test_measure_follow_up_and_repeated_evidence(tmp_path: Path) -> None:
    root = tmp_path / "5"
    root.mkdir()
    file = TASKS[4][3][0][0]
    initial = {"files": [file], "symbols": [{"f": 0, "src": {"lines": [99, 138]}}]}
    show = dict(action="show", args=[], reply=wire({"initial": initial}))
    args = wire({"symbols": ["test"], "line": 175})
    window = dict(
        action="inspect", args=[args], reply=wire({"window": {"file": file, "lines": [171, 179]}})
    )
    log = [show, window, window, dict(action="answer")]
    (root / "a").write_text("".join(wire(r) + "\n" for r in log))
    (root / "a.time").write_text(
        "0 1\n2 3000000000\n4000000000 5000000000\n6000000000 7000000000\n"
    )
    row = dict(
        task=5, session="a", replies=500, requests=100, answer=40, behavior=True, locations=True
    )
    stats = measure(tmp_path, row)
    assert stats["total"] == 640 and stats["joint"] and stats["visible"] == 3
    assert stats["windows"] == stats["after"] == stats["duplicate_requests"] == 1
    assert stats["first"] == 3 and stats["seconds"] == 7 and stats["repeated"] == 9
