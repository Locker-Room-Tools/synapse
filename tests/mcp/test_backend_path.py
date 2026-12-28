"""An explicitly bound server borrows one path provider without owning its lifecycle."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from typing import Any
from unittest.mock import patch

import anyio
import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import TextContent

from synapse.core.index import ReadProjections, symbol_handle
from synapse.core.models import Relation
from synapse.core.watch import PathOwners, SemanticWorkspace
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools
from synapse.mcp.workspace import PluginWorkspace
from tests.core.navigation.test_backend_path import assert_path_source, ready, setup_project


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
    unavailable = path(server, tmp_path, keys)
    assert unavailable["status"] == "unavailable"
    assert unavailable["coverage"]["reason"] == "pending"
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


@pytest.mark.parametrize("orient_first", [True, False])
def test_plugin_activates_only_the_granted_root_and_releases_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, orient_first: bool
) -> None:
    root = tmp_path.resolve()
    other = root / "worktree"
    other.mkdir()
    _, host, request = setup_project(root)
    _, _, foreign = setup_project(other)
    monkeypatch.setattr("synapse.mcp.tools._navigation_workspace", Path)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    selected: list[Path] = []

    def select(path: Path) -> SemanticWorkspace:
        selected.append(path)
        return host

    monkeypatch.setattr("synapse.mcp.workspace.project_workspace", select)
    server = FastMCP("plugin")
    plain = FastMCP("plain")
    register_tools(plain, ToolProfile.DEFAULT)
    with ExitStack() as lifetime:
        register_tools(server, ToolProfile.DEFAULT, workspace=PluginWorkspace(lifetime))
        tools = {tool.name: tool for tool in anyio.run(server.list_tools)}
        assert set(tools) == {"synapse_orient", "synapse_inspect"}
        assert "definition" in json.dumps(
            tools["synapse_inspect"].inputSchema["properties"]["mode"]
        )
        structural = path(plain, other, foreign.symbols)
        assert path(server, other, foreign.symbols) == structural
        assert not selected
        if orient_first:
            anyio.run(server.call_tool, "synapse_orient", {"workspace_path": str(root)})
        else:
            path(server, root, request.symbols)
        assert selected == [root]
        ready(host)
        assert path(server, root, request.symbols)["coverage"]["scope"] == "verified-backend-calls"
        assert path(server, other, foreign.symbols) == structural
        assert selected == [root]
    assert host.current() is None


@pytest.mark.parametrize("available", [True, False])
def test_plugin_definition_selects_only_on_an_approved_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, available: bool
) -> None:
    root = tmp_path.resolve()
    _, host, request = setup_project(root)
    monkeypatch.setattr(host, "_provider", "rust-analyzer")
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    monkeypatch.setenv("_SYNAPSE_PLUGIN_CWD", "1")
    monkeypatch.setattr("synapse.mcp.tools.ensure_navigation_ready", Path)
    server = FastMCP("plugin")
    args = dict(symbols=[request.symbols[0]], mode="definition", line=1, column=12)

    def lookup(workspace: Path) -> dict[str, Any]:
        result = anyio.run(
            server.call_tool, "synapse_inspect", dict(args, workspace_path=str(workspace))
        )
        assert not isinstance(result, dict)
        (item,) = result
        assert isinstance(item, TextContent)
        return dict(json.loads(item.text))

    with (
        ExitStack() as lifetime,
        patch(
            "synapse.mcp.workspace.project_workspace", return_value=host if available else None
        ) as select,
    ):
        register_tools(server, ToolProfile.DEFAULT, workspace=PluginWorkspace(lifetime))
        anyio.run(server.list_tools)
        with pytest.raises(ToolError, match="absolute project root"):
            lookup(Path("."))
        with pytest.raises(ToolError, match="host-approved workspace"):
            lookup(root.parent)
        select.assert_not_called()
        first = lookup(root)
        if available:
            ready(host)
            assert lookup(root)["definition"]["line"] == 2
            with patch.object(host, "current", side_effect=[host.current(), None]):
                stale = lookup(root)
            assert stale["definition_rejected"] == "stale" and "definition" not in stale
        else:
            assert first["definition_rejected"] == "unavailable" and "definition" not in first
            assert path(server, root, request.symbols)["status"] == "found"
        select.assert_called_once_with(root)
    assert host.current() is None


def test_plugin_grant_is_fixed_and_failed_selection_is_not_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    selected: list[Path] = []
    monkeypatch.setattr("synapse.mcp.workspace.project_workspace", selected.append)
    with ExitStack() as lifetime:
        untrusted = PluginWorkspace(lifetime)
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        assert untrusted.select(root) is None
        assert not selected
        plugin = PluginWorkspace(lifetime)
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert list(pool.map(plugin.select, [root] * 8)) == [None] * 8
        assert selected == [root]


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
        assert_path_source(fresh)
        current = host.current()
        assert current and fresh["coverage"]["generation"] == current.generation


def test_blocked_claims_do_not_fall_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("synapse.mcp.tools._navigation_workspace", Path)
    (tmp_path / "main.go").write_text("package p\nfunc Entry() { Leaf() }\nfunc Leaf() {}\n")
    (tmp_path / "other.py").write_text("def one(): two()\ndef two(): pass\n")
    index, host, req = setup_project(tmp_path)
    with index.read_session() as reads:
        ids = {
            s.name: symbol_handle(s.id)
            for file in ("main.go", "other.py")
            for s in reads.list_symbols_for_file(file)
        }
    group = PathOwners(host.root, {"rust": host, "go": None})
    server, plain = FastMCP("group"), FastMCP("plain")
    register_tools(server, ToolProfile.DEFAULT, workspace=group)
    register_tools(plain, ToolProfile.DEFAULT)
    assert anyio.run(plain.list_tools) == anyio.run(server.list_tools)
    with group.watch(events=False):
        ready(host)
        assert path(server, tmp_path, req.symbols)["status"] == "found"
        other = ids["one"], ids["two"]
        assert path(server, tmp_path, other) == path(plain, tmp_path, other)
        for keys in (
            (ids["Entry"], ids["Leaf"]),
            (ids["Entry"], ids["two"]),
            (req.symbols[0], ids["one"], req.symbols[-1]),
        ):
            gap = path(server, tmp_path, keys)
            assert gap["status"] == "unavailable" and not {"src", "nodes", "hops"}.intersection(gap)


def test_plugin_selects_approved_pair_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    pair = ("go.mod", "tsconfig.json")
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    selected: list[tuple[Path, tuple[str, ...]]] = []

    def select_pair(
        path: Path, manifests: tuple[str, ...], *, monitors: tuple[SemanticWorkspace, ...]
    ) -> PathOwners:
        assert not monitors
        selected.append((path, manifests))
        return PathOwners(path, {"go": None, "typescript": None, "tsx": None})

    monkeypatch.setattr("synapse.mcp.workspace.approved_workspace", select_pair)
    with ExitStack() as lifetime, ThreadPoolExecutor(max_workers=4) as pool:
        plugin = PluginWorkspace(lifetime, approved_manifests=pair)
        assert plugin.select(root.parent) is None and not selected
        groups = list(pool.map(plugin.select, [root] * 8))
        assert groups[0] and all(group is groups[0] for group in groups)
        assert selected == [(root, pair)]


def test_plugin_starts_only_supplied_monitors_on_granted_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    _, host, _ = setup_project(root)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    with ExitStack() as lifetime:
        plugin = PluginWorkspace(
            lifetime, approved_monitors=(host,), approved_manifests=("tsconfig.json",)
        )
        assert plugin.select(root.parent) is None and not host._running
        group = plugin.select(root)
        assert isinstance(group, PathOwners) and group is plugin.select(root)
        assert group.owners == {"typescript": None, "tsx": None, "javascript": None, "rust": host}
        ready(host)
    assert host.current() is None and not host._running


def test_client_project_requires_grant_and_respects_explicit_manifests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from synapse.mcp.workspace import select_workspace

    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_CSHARP_PROJECT", "Api/Api.csproj")
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    with (
        patch("synapse.mcp.workspace.project_workspace", side_effect=AssertionError),
        patch("synapse.mcp.workspace.approved_workspace", return_value=None) as approved,
        ExitStack() as lifetime,
    ):
        assert select_workspace(root, None, ()) is None
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        plugin = PluginWorkspace(lifetime)
        assert plugin.select(root.parent) is None
        approved.assert_not_called()
        plugin.select(root)
        approved.assert_called_once_with(root, ("Api/Api.csproj",), monitors=())
        approved.reset_mock()
        for bad in ("go.mod", "../Api.csproj", ""):
            monkeypatch.setenv("SYNAPSE_CSHARP_PROJECT", bad)
            assert select_workspace(root, None, ()) is None
        approved.assert_not_called()
        select_workspace(root, ("go.mod",), ())
        approved.assert_called_once_with(root, ("go.mod",), monitors=())


def test_ordinary_inspect_reuses_selected_roslyn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.core.navigation.test_published_call import published_overload

    root = tmp_path.resolve()
    _, req, host, target = published_overload(root)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    monkeypatch.setattr("synapse.mcp.tools._navigation_workspace", Path)
    server = FastMCP("published")

    def read() -> str:
        result = anyio.run(
            server.call_tool,
            "synapse_inspect",
            dict(symbols=list(req.symbols), workspace_path=str(root)),
        )
        assert not isinstance(result, dict)
        (item,) = result
        assert isinstance(item, TextContent)
        return item.text

    with (
        ExitStack() as lifetime,
        patch("synapse.mcp.workspace.select_workspace", return_value=host) as select,
        patch.object(host, "watch", return_value=ExitStack()),
    ):
        plugin = PluginWorkspace(lifetime)
        register_tools(server, ToolProfile.DEFAULT, workspace=plugin)
        raw = read()
        assert "published_calls" not in json.loads(raw)
        select.assert_not_called()
        assert plugin.select(root) is host
        assert json.loads(read())["published_calls"][0]["h"] == target
        with plugin._lock:
            assert read() == raw
        host.invalidate()
        assert read() == raw
        select.assert_called_once()
