"""Private fixture and accounting gates for local follow-up sessions."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from research.benchmarks.follow60 import assignment, lookup, prepare, request, summarize
from synapse.core.index import SymbolIndex, hash_source
from synapse.core.models import SymbolKind
from synapse.core.workspace import db_file_path
from tests.core.navigation.builders import add_file, make_symbol


def test_balanced_assignments_and_costs_include_errors(tmp_path: Path) -> None:
    for task in range(1, 7):
        folder = tmp_path / str(task)
        folder.mkdir()
        for session in "xyzpq":
            arm = assignment(session, task)
            log = [
                dict(arm=arm, action="show", reply="{}"),
                dict(arm=arm, action="read", reply='{"error":"x"}'),
            ]
            (folder / session).write_text("\n".join(map(json.dumps, log)))
    tokenizer = SimpleNamespace(get_encoding=lambda _: SimpleNamespace(encode_ordinary=str.encode))
    with patch("research.benchmarks.follow60.import_module", return_value=tokenizer):
        totals = summarize(tmp_path)
        assert set(totals) == {"normal", "exact", "both", "start", "full"}
        for cost in totals.values():
            assert cost["show"] == cost["read"] == cost["errors"] == 6
            assert cost["initial_tokens"] == 12
            assert cost["followup_tokens"] == 78
        (tmp_path / "1" / "x").write_text("")
        with pytest.raises(ValueError, match="Missing"):
            summarize(tmp_path)


def test_lookup_filters_imports_and_guards_source_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "repo"
    root.mkdir()
    path = root / "q.py"
    path.write_bytes(b"first\r\nsecond\xe2\x80\xa8inside\n")
    case = dict(root=str(root))
    index = SymbolIndex(db_file_path(root))
    add_file(
        index,
        "q.py",
        [
            make_symbol("i", "QueryFirstAsync", "q.py", kind=SymbolKind.IMPORT),
            make_symbol("fn", "QueryFirstAsync", "q.py", line=2),
            make_symbol("other", "NotQueryFirstAsync", "q.py"),
        ],
        content_hash=hash_source(path.read_bytes()),
    )
    data = json.loads(lookup(index, root, "exact", 1))
    assert data["evidence"]["groups"][0]["total"] == 1
    assert json.loads(request(case, "both", "read", ["q.py", "2", "1"]))["lines"] == [
        "second\u2028inside"
    ]
    for args in (["q.py", "0", "1"], ["q.py", "1", "61"], ["../q.py", "1", "1"]):
        with pytest.raises(ValueError):
            request(case, "full", "read", args)
    path.write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        request(case, "both", "read", ["q.py", "1", "1"])


def test_incomplete_fixture_cannot_start(tmp_path: Path) -> None:
    roots = tmp_path / "roots"
    roots.write_text("{}")
    with pytest.raises(ValueError, match="Missing fixture"):
        prepare(tmp_path / "batch", roots, [])
    assert not (tmp_path / "batch").exists()
