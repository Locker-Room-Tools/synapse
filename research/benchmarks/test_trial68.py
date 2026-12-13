"""Check the real handler and the solver boundary before collecting answers."""

import json
from contextlib import ExitStack
from pathlib import Path

import pytest

from research.benchmarks.trial import wire
from research.benchmarks.trial68 import TASKS, gateway
from synapse.core.index import SymbolIndex
from synapse.core.workspace import db_file_path
from tests.core.navigation.builders import add_file, make_symbol


def test_isolated_server_and_fixed_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("RC4_SRC", str(Path("src").resolve()))
    root = tmp_path / "project"
    root.mkdir()
    path = db_file_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    add_file(
        SymbolIndex(path), "a.py", [make_symbol(str(i), "test", "a.py", line=i) for i in (1, 2)]
    )
    case = dict(root=str(root), question="?", terms=["test"], paths=[["private"]])
    with ExitStack() as stack:
        trial = gateway(stack)
        for task in range(1, len(TASKS) + 1):
            assert {trial.arm(s, task) for s in trial.sessions} == {"candidate", "rc4"}
        start = json.loads(trial.reply(case, "candidate", 1, "show", []))
        assert set(start) == {"terms", "tools", "question", "instructions", "evidence"}
        assert len(start["tools"]) == 2 and len(start["evidence"]["matches"]) == 2
        for args in (dict(symbols=["1"], mode="compact"), dict(symbols=["1"], workspace_path="/")):
            assert "error" in json.loads(trial.reply(case, "candidate", 1, "inspect", [wire(args)]))
        result = trial.reply(
            case, "candidate", 1, "inspect", [wire(dict(symbols=["1", "2"], mode="compact"))]
        )
        assert json.loads(result)["coverage"]["scope"] == "compact-one-hop"


def test_source_includes_continuations_and_windows_but_not_relation_pointers() -> None:
    from research.benchmarks.measure68 import source_lines

    file = "x.py"
    page = dict(
        files=[file],
        symbols=[dict(f=0, src=dict(lines=[4, 5]), hypotheses=[[0, 9]])],
        continuations=[dict(f=0, lines=[6, 7])],
    )
    assert source_lines(page) == {(file, i) for i in (4, 5, 6, 7)}
    assert source_lines(dict(window=dict(file=file, lines=[3, 4]))) == {(file, 3), (file, 4)}
    assert source_lines(dict(first=5, file=file, lines=["", "x"])) == {(file, 5), (file, 6)}


def test_first_evidence_and_repeated_source(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from research.benchmarks import measure68

    tokenizer = Mock()
    tokenizer.get_encoding.return_value.encode_ordinary = list
    monkeypatch.setattr(measure68, "import_module", lambda name: tokenizer)
    start = dict(tools=[], instructions="", evidence={})
    page = dict(file="string_slice.go", first=105, lines=["call"])
    log = [
        dict(action="show", reply=wire(start)),
        dict(action="read", reply=wire(page)),
        dict(action="read", reply=wire(page)),
        dict(action="answer"),
    ]
    runs = [dict(run=i, ns=[[i * 1_000_000, 0]] * 3) for i in range(1, 6)]
    result = measure68.measure(log, 2, runs)
    assert result["first"] == 2 and result["first_ms"] == 6
    assert result["wall_ms"] == 9
    assert result["source_sites"] == result["repeated_lines"] == 1
    assert result["read"] == 2 * len(wire(page))
