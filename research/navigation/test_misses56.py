"""Controls for the offline path-miss audit."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from research.navigation.flows52 import compiler_graph, replay
from research.navigation.leads56 import Evidence
from research.navigation.misses56 import distances, gaps, measure, supported
from synapse.core.index import INDEX_WRITER_CONTRACT_VERSION


def test_minimum_gaps_checks_lines_and_alternate_routes() -> None:
    a, b, c, d = (("file.go", n) for n in range(4))
    graph = {a: {b: {2}, c: {3}}, b: {d: {5}}, c: {d: {6}}, d: {a: {9}}}
    calls = {"a": {"b": {1}, "c": {3}}, "b": {"d": {4}}, "d": {"a": {9}}}
    keys = {a: "a", b: "b", c: "c", d: "d"}
    assert distances(calls, "a") == {"a": 0, "b": 1, "c": 1, "d": 2}
    assert gaps(graph, calls, keys, a) == {a: 0, b: 1, c: 0, d: 1}
    del keys[c]
    assert gaps(graph, calls, keys, a)[d] == 2


def test_one_weak_site_never_becomes_a_proven_call() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE symbols(id, name, handle, file_path, language, start_line, end_line);
            INSERT INTO symbols VALUES ('a','A','a','a.go','go',1,5),('b','B','b','a.go','go',6,10),
                ('c','C','c','c.go','go',1,5),('d','D','d','c.go','go',6,10);
            CREATE TABLE relations(id, kind, from_symbol_id, to_symbol_id, from_file_path,
                start_line, start_byte_col, to_name, usage_kind, resolution, confidence);
            INSERT INTO relations VALUES
                (1,'references','a','b','a.go',2,1,'B','invocation','scoped','medium'),
                (2,'references','b',NULL,'a.go',8,3,'C',NULL,'ambiguous','low'),
                (3,'references','c','d','c.go',4,1,'D','invocation','exact','high');
        """)
        index = Evidence(db)
        assert "d" not in distances(index.calls, "a")
        hint = index.lead("a", "d")
        assert hint and hint["status"] == "not-found" and not hint["exhaustive"]
        assert hint["basis"] == "neutral-reference" and hint["use"] is None
        assert hint["site"] == [8, 3] and hint["same_name"] == 1
        a, b, c, d = ("a.go", 0), ("a.go", 5), ("c.go", 0), ("c.go", 5)
        ids = {"a": a, "b": b, "c": c, "d": d}
        handles = {v: k for k, v in ids.items()}
        graph = {a: {b: {2}}, b: {c: {8}}, c: {d: {4}}}
        assert supported(hint, graph, handles, ids, (a, d))
        graph[b][c] = {9}
        assert not supported(hint, graph, handles, ids, (a, d))
        for change in (
            "start_line=12",
            "from_file_path='c.go'",
            "to_symbol_id='a'",
            "usage_kind='declared-type'",
        ):
            db.execute("SAVEPOINT probe")
            db.execute(f"UPDATE relations SET {change} WHERE id=2")
            assert Evidence(db).lead("a", "d") is None
            db.execute("ROLLBACK TO probe")


def test_replay_diagnostics_preserve_cost_and_reject_misaligned_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    root = tmp_path / "project"
    root.mkdir()
    for name, body in (("A", "B()"), ("B", ""), ("C", "")):
        (root / f"{name}.go").write_bytes(f"package p\nfunc {name}() {{ {body} }}".encode())
    sites = tmp_path / "sites.jsonl"
    sites.write_text(
        "\n".join(
            json.dumps(
                dict(
                    site=[f"{src}.go", 2],
                    compiler=dict(Caller=10, Line=2, Target=dict(File=f"{dst}.go", Offset=10)),
                )
            )
            for src, dst in (("A", "B"), ("B", "C"))
        )
    )
    graph = compiler_graph(sites)
    tokenizer = SimpleNamespace(get_encoding=lambda _: SimpleNamespace(encode_ordinary=str.encode))
    with (
        patch("research.navigation.flows52.import_module", return_value=tokenizer),
        patch("research.navigation.misses56.import_module", return_value=tokenizer),
        patch("research.navigation.orient58.import_module", return_value=tokenizer),
    ):
        (base,) = replay(root, graph, None)
        (trace,) = replay(root, graph, None, diagnostics=True)
        assert base["status"] == "not-found" and all(trace[k] == v for k, v in base.items())
        assert sum(trace["parts"]) == base["tokens"]
        run = dict(writer=INDEX_WRITER_CONTRACT_VERSION, rows=[trace])
        (result,) = measure(root, sites, "go", run)
        assert result["reason"] == "disconnected" and result["gaps"] == 1
        assert result["fallback"] == trace["parts"][-1]
        (comparison,) = measure(root, sites, "go", run, orient=True)
        arms = comparison["arms"]
        assert arms["original"]["tokens"] == trace["tokens"]
        assert all(result["status"] == "not-found" for result in arms.values())
        assert all(
            result["tokens"] - result["orient"] == sum(trace["parts"][1:])
            for result in arms.values()
        )
        trace["pair"] = []
        with pytest.raises(ValueError, match="Trace"):
            list(measure(root, sites, "go", run))
