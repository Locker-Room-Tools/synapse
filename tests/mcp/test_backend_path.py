"""An explicitly bound server borrows one path provider without owning its lifecycle."""

import json
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp.server.fastmcp import FastMCP
from mcp.types import TextContent

from synapse.core.index import ReadProjections, symbol_handle
from synapse.core.models import Relation
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools
from tests.core.navigation.test_backend_path import ready, setup_project


def path(server: FastMCP, root: Path, keys: tuple[str, ...]) -> dict[str, Any]:
    result = anyio.run(
        server.call_tool,
        "synapse_inspect",
        dict(symbols=list(keys), workspace_path=str(root), mode="path", focus="source"),
    )
    assert not isinstance(result, dict)
    (item,) = result
    assert isinstance(item, TextContent) and len(item.text) <= 9600
    data: dict[str, Any] = json.loads(item.text)
    return data


def test_server_scope_and_provider_lifetime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("synapse.mcp.tools._navigation_workspace", Path)
    (tmp_path / "other.py").write_text("def entry(): return leaf()\ndef leaf(): return 1\n")
    index, host, request = setup_project(tmp_path, "inactive")
    keys = request.symbols
    with index.read_session() as reads:
        ids = {s.name: symbol_handle(s.id) for s in reads.list_symbols_for_file("other.py")}
    python = ids["entry"], ids["leaf"]
    other = tmp_path / "second"
    other.mkdir()
    _, second, foreign = setup_project(other)
    server = FastMCP("scoped")
    plain = FastMCP("plain")
    register_tools(plain, ToolProfile.DEFAULT)
    register_tools(server, ToolProfile.DEFAULT, workspace=host)
    register_tools(server, ToolProfile.DEFAULT, workspace=host)
    assert anyio.run(plain.list_tools) == anyio.run(server.list_tools)
    with pytest.raises(ValueError, match="Cannot change"):
        register_tools(server, ToolProfile.DEFAULT, workspace=second)
    assert path(server, tmp_path, keys)["status"] == "unavailable"
    with host.watch(events=False):
        ready(host)
        assert path(plain, tmp_path, keys)["status"] == "found"
        miss = path(server, tmp_path, keys)
        assert miss["status"] == "not-found" and miss["coverage"]["excluded_sites"] == {
            "inactive": 1
        }
        assert path(server, other, foreign.symbols) == path(plain, other, foreign.symbols)
        assert path(server, tmp_path, python) == path(plain, tmp_path, python)
        assert path(server, tmp_path, python)["status"] == "found"
        assert path(server, tmp_path, (keys[0], python[0], keys[1]))["status"] == "unavailable"
        (tmp_path / "build").write_text("pending")
        assert path(server, tmp_path, keys)["status"] == "unavailable"
        assert path(plain, tmp_path, keys)["status"] == "found"
    assert path(server, tmp_path, keys)["status"] == "unavailable"


def test_superseded_path_drops_source_over_mcp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("synapse.mcp.tools._navigation_workspace", Path)
    _, host, request = setup_project(tmp_path)
    server = FastMCP("scoped")
    register_tools(server, ToolProfile.DEFAULT, workspace=host)
    original = ReadProjections.reference_at

    def race(reads: ReadProjections, file_path: str, line: int, column: int) -> Relation | None:
        site = original(reads, file_path, line, column)
        (tmp_path / "build").write_text("pending")
        return site

    with host.watch(events=False):
        ready(host)
        with monkeypatch.context() as scoped:
            scoped.setattr(ReadProjections, "reference_at", race)
            stale = path(server, tmp_path, request.symbols)
        assert stale["status"] == "stale" and not {"nodes", "hops", "src"}.intersection(stale)
        (tmp_path / "build").write_text("next")
        ready(host)
        fresh = path(server, tmp_path, request.symbols)
        assert fresh["status"] == "found" and fresh["src"]
        current = host.current()
        assert current and fresh["coverage"]["generation"] == current.generation
