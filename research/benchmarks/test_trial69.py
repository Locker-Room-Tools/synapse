"""Both arms use the same schema and real MCP handling without an implicit first query."""

import json
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.trial import wire
from research.benchmarks.trial69 import TASKS, analyze, experiment


def test_setup_discloses_only_assigned_terms(tmp_path: Path) -> None:
    case = dict(question="?", terms=["secret"], root=str(tmp_path), paths=["private"])
    with ExitStack() as stack:
        trial = experiment(stack)
        for task in range(1, trial.count + 1):
            arms = [trial.arm(s, task) for s in trial.sessions]
            assert arms[0] != arms[1] and arms[:2] == arms[2:][::-1]
        fixed, free = [
            json.loads(trial.reply(case, arm, 1, "show", [])) for arm in ("fixed", "free")
        ]
        assert fixed.pop("required_terms") == ["secret"]
        assert fixed == free and set(free) == {"instructions", "tools", "question"}
        assert len(free["tools"]) == 2


def test_first_query_and_late_reads(tmp_path: Path) -> None:
    folder = tmp_path / "1"
    folder.mkdir()
    page = dict(first=1952, file="core.py", lines=["x"] * 7)
    query = dict(terms=TASKS[0][1].split())
    actions = [
        dict(action="orient", args=[wire(query)], reply="{}"),
        dict(action="read", reply=wire(page)),
        dict(action="read", reply=wire(page)),
    ]
    log = folder / "a"
    log.write_text("".join(wire(r) + "\n" for r in [{}, *actions, {}]))
    row = dict(task=1, session="a", arm="fixed")
    result = analyze(tmp_path, row)
    assert (result["calls"], result["visible"], result["after_sites"]) == (3, 2, 1)
    assert result["repeated"] == 7
    log.write_text(log.read_text().replace("resolve_command", "wrong"))
    with pytest.raises(ValueError, match="Changed fixed"):
        analyze(tmp_path, row)


def test_followup_targets_and_nested_source(tmp_path: Path) -> None:
    folder = tmp_path / "1"
    folder.mkdir()
    page = dict(
        files=["core.py", "other.py"],
        symbols=[
            dict(f=0, src=dict(lines=[1, 3], text="a\nb\nc")),
            dict(f=0, src=dict(lines=[2, 2], text="b")),
            dict(f=1, src=dict(lines=[2, 2], text="b")),
        ],
    )
    query = dict(terms=["x"])
    log = [
        {},
        dict(action="orient", args=[wire(query)], reply=wire(dict(matches=["s_old"]))),
        dict(action="orient", args=[wire(query)], reply=wire(dict(matches=["s_old", "s_new"]))),
        dict(action="inspect", args=[wire(dict(symbols=["s_old", "s_new"]))], reply=wire(page)),
        {},
    ]
    (folder / "a").write_text("".join(wire(r) + "\n" for r in log))
    row = analyze(tmp_path, dict(task=1, session="a", arm="free"))
    assert row["new_targets"] == row["nested"] == 1
    assert row["repeated"] == 0
