"""Replay both descriptions and check compact boundaries on the frozen roots."""

import json
import os
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path

from research.benchmarks.guidance07 import GLOBAL
from research.benchmarks.guidance08 import GUIDE, ORIGINAL, TASKS, experiment
from research.benchmarks.measure05 import measure
from research.benchmarks.measure68 import source_lines
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial71 import prepare


def test_frozen_comparison(tmp_path: Path) -> None:
    enc = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    base = tmp_path / "pilot"
    prepare(base, json.loads(Path(os.environ["GUIDANCE05_ROOTS"]).read_text()), TASKS)
    with ExitStack() as stack:
        trial = experiment(stack)
        for i, (_, anchors, _, sites) in enumerate(TASKS, 1):
            order = "".join(trial.arm(s, i) for s in trial.sessions)
            assert order == ("ACCA" if i % 2 else "CAAC")
            folder = base / str(i)
            case = json.loads((folder / "case").read_text())
            a, c = [trial.reply(case, arm, i, "show", []) for arm in "AC"]
            candidate = json.loads(c)
            tool = next(t for t in candidate["tools"] if t["name"] == "synapse_inspect")
            assert tool["description"].count(GUIDE) == 1
            tool["description"] = tool["description"].replace(GUIDE, ORIGINAL)
            assert wire(candidate) == a
            assert len(enc(c)) - len(enc(a)) == 5
            page = json.loads(a)
            assert page["global_instructions"] == GLOBAL and len(page["tools"]) == 2
            assert ("initial" in page) == (i == 8)
            assert ("handles" in page) == (5 <= i <= 7)
            if i == 8:
                assert set(sites) <= source_lines(page["initial"])
            elif anchors:
                params = wire(dict(symbols=page["handles"]))
                full = json.loads(trial.reply(case, "A", i, "inspect", [params]))
                assert set(sites) <= source_lines(full)
                if i == 7:
                    check_structure_and_compact(trial, case, full)
            for session in trial.sessions:
                record(base, session, i, "show", [], trial)
                record(base, session, i, "orient", [wire(dict(terms=["main"]))], trial)
                record(base, session, i, "answer", [wire(dict(sites=sites, fact="pilot"))], trial)
                (folder / f"{session}.time").write_text("1 2\n3 4\n5 6\n")
        blind(base, trial)
        with (base / "scores.jsonl").open("w") as out:
            for line in (base / "judge.jsonl").read_text().splitlines():
                print(wire({"id": json.loads(line)["id"], "pass": True}), file=out)
        rows = [measure(base, r, TASKS) for r in join(base, trial)]
        assert len(rows) == 32
        assert all(r["locations"] and r["joint"] == (r["task"] == 8) for r in rows)


def check_structure_and_compact(trial: Trial, case: Row, full: Row) -> None:
    symbol = full["symbols"][0]
    assert symbol["parent"]["n"] == "ClickException"
    peer = next(p for p in symbol["class_peers"] if p["n"] == "__str__")
    handles = case["handles"] + [peer["h"], symbol["parent"]["h"]]

    def inspect(count: int, **kwargs: str) -> Row:
        args = [wire(dict(symbols=handles[:count], mode="compact", **kwargs))]
        a, c = [trial.reply(case, group, 7, "inspect", args) for group in "AC"]
        assert a == c
        page: Row = json.loads(a)
        return page

    for n in range(1, 5):
        page = inspect(n)
        assert page == inspect(n, focus="default")
        assert "compact requires" in inspect(n, focus="source")["error"]
        if n in (2, 3):
            assert set(TASKS[6][3]) <= source_lines(page)
            assert "parent" not in page["symbols"][0]
        else:
            assert "compact requires" in page["error"]
