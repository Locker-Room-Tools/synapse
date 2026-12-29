"""Public shell navigation and its correspondence to the MCP projection."""

import io
import json
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from synapse.cli.main import main
from synapse.core import lifecycle
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.trust import SESSION_GRANT
from synapse.core.workspace import db_path
from synapse.mcp.tools import synapse_inspect, synapse_orient
from tests.core.navigation.test_backend_path import setup_project


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "example"
    (root / "app").mkdir(parents=True)
    (root / ".git").mkdir()
    (root / "app/__init__.py").touch()
    (root / "app/store.py").write_text("def save(): return 42\n")
    (root / "other.py").write_text("def save(): return 0\n")
    (root / "app/route.py").write_text(
        "from app.store import save\ndef checkout():\n    return save()\n"
    )
    monkeypatch.chdir(root / "app")
    index_workspace(root)
    # Hold the same snapshot for the CLI and MCP without a background writer.
    monkeypatch.setattr(lifecycle, "navigation_repair_reason", lambda root: None)
    return root


def query(capsys: pytest.CaptureFixture[str], *args: str) -> dict[str, Any]:
    assert main([*args, "--json"]) == 0
    out, err = capsys.readouterr()
    assert not err and len(out.splitlines()) == 1
    page: dict[str, Any] = json.loads(out)
    assert "coverage" in page and "payload_complete" in page
    assert "files" not in page
    return page


def test_ranked_paths_and_scope(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    terms = ["save", "app/store.py", "absent"]
    page = query(capsys, "orient", *terms)
    wire = json.loads(synapse_orient(terms, workspace_path=str(project)))
    fields = wire["match_fields"]
    assert [(m["handle"], m["file"], m["line"]) for m in page["matches"]] == [
        (r[fields.index("h")], wire["files"][r[fields.index("f")]], r[fields.index("l")])
        for r in wire["matches"]
    ]
    assert page["coverage"] == wire["coverage"]
    assert page["unmatched_terms"] == ["absent"]
    assert page["file_matches"][0]["file"] == "app/store.py"
    (scoped,) = query(capsys, "orient", "save", "--path-scope", "app")["matches"]
    assert scoped["file"] == "app/store.py"
    assert query(capsys, "orient", "absent")["matches"] == []
    assert query(capsys, "orient")["map"]["areas"][0]["path"] is not None
    index_workspace(project / "app")
    local = query(capsys, "orient", "save", "--workspace", str(project / "app"))
    assert local["matches"][0]["file"] == "store.py"


def test_pipe_handles_and_reuse_a_site(
    project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    matches = query(capsys, "orient", "checkout", "save")["matches"]
    handles = {row["file"]: row["handle"] for row in matches}
    caller, target = handles["app/route.py"], handles["app/store.py"]
    wire = json.loads(synapse_inspect([caller, target], workspace_path=str(project)))
    for batch in (f"{caller}\n{target}\n", json.dumps([caller, target])):
        monkeypatch.setattr(sys, "stdin", io.StringIO(batch))
        page = query(capsys, "inspect", "-")
        assert page["coverage"] == wire["coverage"]
        first, second = page["symbols"]
        assert first["handle"] == caller and second["handle"] == target
        assert first["src"] == wire["symbols"][0]["src"]
        (call,) = first["callees"]
        assert call["handle"] == target and call["file"] == "app/store.py"
        assert second["callers"][0]["handle"] == caller
        (site,) = call["sites"]
        assert site["file"] == first["file"] and site["line"] == 3
        assert site["usage_kind"] == "invocation"
        wire_site = wire["symbols"][0]["callees"][0][4][0]
        assert [site["resolution"], site["confidence"]] == wire_site[2:4]
    window = query(capsys, "inspect", caller, "--line", str(site["line"]))["window"]
    assert window["handle"] == caller and window["calls"] == [{"name": "save", "column": 12}]


def test_crowding_and_shared_siblings(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (project / "group.py").write_text(
        "class Group:\n" + "".join(f"    def task_{i}(self): pass\n" for i in range(35))
    )
    index_workspace(project)
    result = query(capsys, "orient", "task")
    assert result["crowded_terms"] == {"task": 35}
    assert result["coverage"]["omitted"] > 0
    handles = [m["handle"] for m in result["matches"][:2]]
    first, second = query(capsys, "inspect", *handles)["symbols"]
    assert first["parent"]["name"] == "Group"
    assert first["siblings"] == second["siblings"]
    assert second["siblings"][0]["handle"] == first["parent"]["handle"]


def test_continuation_and_stale_file(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = project / "long.py"
    source.write_text("def long_func():\n" + "    print('abcdefghij')\n" * 540)
    index_workspace(project)
    index = SymbolIndex(db_path(project), read_only=True)
    (symbol,) = index.list_symbols_for_file("long.py")
    page = query(capsys, "inspect", symbol.id)
    row = page["symbols"][0]
    assert row["callees"][0]["handle"] is None
    assert row["callees"][0]["sites_omitted"] > 0
    token = row["src"]["next"]
    (more,) = query(capsys, "inspect", token)["continuations"]
    assert more["lines"][0] == row["src"]["lines"][1] + 1
    assert more["handle"] == row["handle"] and more["file"] == "long.py"
    source.write_text("def long_func(): pass\n")
    stale = query(capsys, "inspect", row["handle"])["symbols"][0]
    assert stale["src_stale"] and stale["callees"][0]["sites"][0]["line"] is None
    index_workspace(project)
    assert query(capsys, "inspect", token)["continuation_rejected"][0]["reason"] == "stale"
    assert query(capsys, "inspect", "s_" + "Z" * 22)["missing"] == ["s_" + "Z" * 22]


def test_only_definition_selects_the_provider(
    project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, host, request = setup_project(project)
    monkeypatch.setattr(host, "_provider", "rust-analyzer")
    monkeypatch.setenv(SESSION_GRANT, str(project))
    monkeypatch.delenv("SYNAPSE_CSHARP_PROJECT", raising=False)
    caller = request.symbols[0]
    with patch("synapse.mcp.workspace.project_workspace", return_value=host) as select:
        target = query(capsys, "orient", "foo")["matches"][0]["handle"]
        query(capsys, "inspect", caller)
        calls = query(capsys, "inspect", caller, "--line", "1")["window"]["calls"]
        (column,) = (site["column"] for site in calls if site["name"] == "foo")
        select.assert_not_called()
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([caller])))
        result = query(capsys, "inspect", "-", "--definition", f"1:{column}")
        select.assert_called_once_with(project)
    assert result["definition"]["handle"] == target
    assert result["definition"]["provider"] == "rust-analyzer"


def test_line_and_definition_are_exclusive(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["inspect", "one", "--line", "3", "--definition", "3:12"])
    out, err = capsys.readouterr()
    assert exc.value.code == 2 and not out and "--definition" in err and "--line" in err


def test_definition_requires_exact_approval(
    project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(SESSION_GRANT, raising=False)
    caller = query(capsys, "orient", "checkout")["matches"][0]["handle"]
    args = ("inspect", caller, "--definition", "3:12")
    assert query(capsys, *args)["definition_rejected"] == "untrusted"
    monkeypatch.setenv(SESSION_GRANT, str(project))
    assert query(capsys, *args)["definition_rejected"] == "unavailable"
    assert main([*args, "--workspace", str(project / "app" / "..")]) == 2
    out, err = capsys.readouterr()
    assert not out and "workspace" in err
    monkeypatch.delenv(SESSION_GRANT)
    assert query(capsys, *args)["definition_rejected"] == "untrusted"
    assert query(capsys, "inspect", caller)["symbols"][0]["name"] == "checkout"


@pytest.mark.parametrize(
    ("args", "data"),
    [
        (["orient", *(["term"] * 13)], ""),
        (["inspect", "-"], ""),
        (["inspect", "-"], '["one", null]'),
        (["inspect", "-"], "[broken"),
        (["inspect", "-"], '{"matches":[]}'),
        (["inspect", "-"], "s" * 65537),
        (["inspect", "-"], "s_abc\n" * 9),
        (["inspect", "-", "other"], ""),
        (["inspect", "one", "--line", "0"], ""),
        (["inspect", "one", "--definition", "3"], ""),
        (["inspect", "one", "--definition", "0:12"], ""),
        (["inspect", "one", "--definition", "3:0"], ""),
        (["inspect", "one", "--definition", "3:1:2"], ""),
        (["inspect", "-", "--definition", "3:12"], "one\ntwo"),
        (["inspect", "c_example@1:abc", "--definition", "3:12"], ""),
        (["orient", "--workspace", "missing"], ""),
    ],
)
def test_invalid_requests_do_not_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    data: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "stdin", io.StringIO(data))
    assert main([*args, "--json"]) == 2
    out, err = capsys.readouterr()
    assert not out and "error:" in err and "Traceback" not in err
    assert not (tmp_path / "synapse-data").exists()
