"""Controls for the offline repair ranking and C# ablation."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from research.navigation.gaps57 import candidates, repairs


def test_repeated_paths_count_once_but_keep_alternative_repairs() -> None:
    a, b, c, d, e = (("file.go", n) for n in range(5))
    graph = {a: {b: {2, 3}, c: {4}}, b: {d: {5}, c: {6}}, c: {d: {7}}, d: {e: {9}}}
    keys = {a: "a", b: "b", c: "c", d: "d", e: "e"}
    calls = {"a": {"b": {3}, "c": {4}}, "b": {"c": {6}, "d": {99}}}
    assert repairs(graph, calls, keys, [(a, d)]) == {(b, d): {0}, (c, d): {0}}
    with pytest.raises(ValueError, match="Missing"):
        repairs(graph, calls, keys, [(a, e)])
    with pytest.raises(ValueError, match="Already"):
        repairs(graph, calls, keys, [(a, b)])


def test_same_owner_probe_rejects_receivers_same_file_and_overloads(tmp_path: Path) -> None:
    (tmp_path / "a.cs").write_text("M();\nx.M();\n")
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE symbols(id, qualified_name, kind, file_path);
            INSERT INTO symbols VALUES ('1','A.F','method','a.cs'),('2','A.M','method','a.cs'),
                ('3','B.M','method','b.cs');
            CREATE TABLE relations(id,from_symbol_id,to_name,start_line,start_byte_col,kind,
                                   usage_kind,resolution);
            INSERT INTO relations VALUES
                ('4','1','M',1,1,'references','invocation','ambiguous'),
                ('5','1','M',2,3,'references','invocation','ambiguous');
        """)
        assert candidates(db, tmp_path) == []
        db.execute("UPDATE symbols SET file_path='b.cs' WHERE id='2'")
        assert candidates(db, tmp_path) == [("2", "4")]
        db.execute("INSERT INTO symbols VALUES ('6','A.M','method','b.cs')")
        assert candidates(db, tmp_path) == []
