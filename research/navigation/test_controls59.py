"""A readable weak site can point to an unrelated local method."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from research.navigation.context57 import site_excerpt
from research.navigation.controls59 import policies, site_supported
from research.navigation.leads56 import Evidence
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_file_path

START = """class A {
    public string Start(string[] values) => string.Join("-", values);
}
class B {
    public string Join() => C.End();
}
"""
END = 'class C { public static string End() => "unrelated"; }'


def test_site_needs_both_endpoints_and_the_physical_line() -> None:
    caller, target = ("a", 0), ("b", 50)
    lead = {"caller": {"h": "c"}, "candidate": {"h": "t"}, "site": [2, 8]}
    ids = {"c": caller, "t": target}
    graph = {caller: {target: {2}}}
    assert site_supported(lead, graph, ids)
    assert not site_supported(dict(lead, site=[3, 8]), graph, ids)
    assert not site_supported(lead, graph, {"c": caller})
    assert not site_supported(lead, graph, {"c": caller, "t": ("b", 100)})


def test_wrong_receiver_passes_even_the_same_file_filter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    root = tmp_path / "project"
    root.mkdir()
    (root / "A.cs").write_text(START)
    (root / "C.cs").write_text(END)
    assert not index_workspace(root, force=True).failed_files
    with closing(sqlite3.connect(db_file_path(root))) as db:
        db.row_factory = sqlite3.Row
        evidence = Evidence(db)
    keys = {row["name"]: key for key, row in evidence.nodes.items()}
    lead = evidence.lead(keys["Start"], keys["End"])
    assert lead and lead["resolution"] == "unresolved"
    assert lead["candidate"]["line"] == 5
    assert policies(lead) == ["broad", "single", "suffix", "invocation", "same-file"]
    assert policies(dict(lead, same_name=2)) == ["broad"]
    assert policies(dict(lead, to_end=None)) == ["broad", "single"]
    assert policies(dict(lead, use=None)) == ["broad", "single", "suffix"]

    with SymbolIndex(db_file_path(root)).read_session() as reads:
        raw = site_excerpt(reads, root, lead, radius=0)
    assert raw
    assert json.loads(raw) == {
        "status": "not-found",
        "coverage": {"exhaustive": False, "basis": "unverified-site"},
        "file": "A.cs",
        "line": 2,
        "column": START.splitlines()[1].index("Join") + 1,
        "first": 2,
        "text": START.splitlines()[1],
    }
