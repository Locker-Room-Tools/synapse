"""Tests for profile-based MCP tool exposure."""

from collections.abc import Mapping
from pathlib import Path

import anyio
import pytest
from mcp.server.fastmcp import FastMCP

from synapse.cli.doctor import expected_tools
from synapse.mcp.profiles import ToolProfile, tool_names_for_profile
from synapse.mcp.server import register_tools

DEFAULT_TOOLS = {
    "synapse_orient",
    "synapse_inspect",
}


def test_default_profile_is_the_minimal_coding_agent_surface() -> None:
    assert set(tool_names_for_profile(ToolProfile.DEFAULT)) == DEFAULT_TOOLS


def test_full_profile_contains_every_tool() -> None:
    full = set(tool_names_for_profile(ToolProfile.FULL))
    assert full >= DEFAULT_TOOLS
    assert "synapse_ensure_workspace" in full
    assert "synapse_query_context" not in full
    assert len(full) == 19


def test_doctor_expectations_derive_from_the_profile_registry() -> None:
    assert expected_tools(ToolProfile.DEFAULT) == set(tool_names_for_profile(ToolProfile.DEFAULT))
    assert expected_tools(ToolProfile.FULL) == set(tool_names_for_profile(ToolProfile.FULL))


def _registered_names(server: FastMCP) -> set[str]:
    return {tool.name for tool in anyio.run(server.list_tools)}


def test_register_tools_exposes_exactly_the_profile_surface() -> None:
    server = FastMCP("synapse-test")
    register_tools(server, ToolProfile.DEFAULT)
    assert _registered_names(server) == DEFAULT_TOOLS


@pytest.mark.parametrize("profile", [ToolProfile.DEFAULT, ToolProfile.FULL])
def test_navigation_rejects_unknown_keys_before_workspace_access(
    profile: ToolProfile, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mcp.types import CallToolRequest, CallToolRequestParams, CallToolResult, TextContent

    from synapse.mcp import tools

    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Unexpected workspace access")

    monkeypatch.setattr(tools, "_navigation_workspace", unexpected)
    server = FastMCP("synapse-test")
    register_tools(server, profile)
    schemas = {tool.name: tool.inputSchema for tool in anyio.run(server.list_tools)}
    handler = server._mcp_server.request_handlers[CallToolRequest]
    for name, key, expected, args in (
        ("synapse_orient", "query", "terms", {}),
        ("synapse_inspect", "include", "symbols", {"symbols": ["py:caller"]}),
    ):
        assert schemas[name]["additionalProperties"] is False
        params = CallToolRequestParams(name=name, arguments={**args, key: "private-value"})
        reply = anyio.run(handler, CallToolRequest(params=params)).root
        assert isinstance(reply, CallToolResult) and reply.isError
        block = reply.content[0]
        assert isinstance(block, TextContent)
        assert key in block.text and expected in block.text and "private-value" not in block.text
    if profile == ToolProfile.FULL:
        assert "query" in schemas["synapse_search_symbols"]["properties"]


def test_register_tools_state_does_not_leak_across_server_instances() -> None:
    """A fresh server must never inherit a collected server's registration state.

    The registry was once keyed by id(server); CPython reuses addresses of
    collected objects, so a fresh probe server could look already-registered
    and expose zero tools. Repeated create-register-drop cycles make address
    reuse overwhelmingly likely within the loop.
    """
    for _ in range(50):
        server = FastMCP("synapse-test")
        register_tools(server, ToolProfile.DEFAULT)
        assert _registered_names(server) == DEFAULT_TOOLS


def test_register_tools_is_idempotent_and_can_widen_to_full() -> None:
    server = FastMCP("synapse-test")
    register_tools(server, ToolProfile.DEFAULT)
    register_tools(server, ToolProfile.DEFAULT)
    register_tools(server, ToolProfile.FULL)
    assert _registered_names(server) == set(tool_names_for_profile(ToolProfile.FULL))


def test_navigation_results_have_single_wire_representation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The budget-bound string is not duplicated into structuredContent."""
    from synapse.mcp import tools

    monkeypatch.setattr(tools, "_navigation_workspace", lambda path=".": tmp_path)
    monkeypatch.setattr(
        tools,
        "orient_workspace",
        lambda index, request, *, workspace_root: '{"matches":[],"coverage":{}}',
    )
    server = FastMCP("synapse-test")
    register_tools(server, ToolProfile.DEFAULT)

    async def call() -> list[object]:
        result = await server.call_tool(
            "synapse_orient", {"terms": ["anything"], "workspace_path": str(tmp_path)}
        )
        assert not isinstance(result, dict)
        return list(result)

    blocks = anyio.run(call)
    assert len(blocks) == 1
    assert getattr(blocks[0], "text", "") == '{"matches":[],"coverage":{}}'


def test_inspect_options_on_the_mcp_request_handler(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from mcp.types import CallToolRequest, CallToolRequestParams, CallToolResult

    from synapse.core.index import SymbolIndex
    from synapse.core.navigation import InspectRequest
    from synapse.mcp import tools

    passed: list[tuple[int | None, str, str]] = []
    columns: list[int | None] = []

    def inspect(index: SymbolIndex, request: InspectRequest, *, workspace_root: Path) -> str:
        passed.append((request.line, request.focus, request.mode))
        columns.append(request.column)
        return "{}"

    monkeypatch.setattr(tools, "_navigation_workspace", lambda path=".": tmp_path)
    monkeypatch.setattr(tools, "inspect_symbols", inspect)
    server = FastMCP("synapse-test")
    register_tools(server, ToolProfile.DEFAULT)
    handler = server._mcp_server.request_handlers[CallToolRequest]

    async def call(extra_arguments: Mapping[str, object]) -> CallToolResult:
        result = await handler(
            CallToolRequest(
                params=CallToolRequestParams(
                    name="synapse_inspect", arguments={"symbols": ["py:caller"], **extra_arguments}
                )
            )
        )
        assert isinstance(result.root, CallToolResult)
        return result.root

    for invalid in (True, False, 6.0, 6.5, "6", "null", [6], None, 0):
        assert anyio.run(call, {"line": invalid}).isError is True, repr(invalid)
    assert not passed
    assert anyio.run(call, {"line": 6}).isError is False
    assert anyio.run(call, {}).isError is False
    for focus in ("source", "callers", "callees", "structure", "impact"):
        assert not anyio.run(call, {"focus": focus}).isError
        assert passed[-1] == (None, focus, "default")
    assert passed[:2] == [(6, "default", "default"), (None, "default", "default")]
    for invalid_args in ({"focus": "arbitrary"}, {"focus": None}, {"focus": "callers", "line": 2}):
        assert anyio.run(call, invalid_args).isError
    assert len(passed) == 7
    assert anyio.run(call, {"mode": "path"}).isError
    assert anyio.run(call, {"mode": "unknown"}).isError
    assert not anyio.run(call, {"symbols": ["a", "b"], "mode": "path"}).isError
    assert passed[-1] == (None, "default", "path")
    assert anyio.run(call, {"mode": "snippet"}).isError
    assert anyio.run(call, {"mode": "snippet", "line": 2, "focus": "source"}).isError
    assert not anyio.run(call, {"mode": "snippet", "line": 2}).isError
    assert passed[7:] == [(None, "default", "path"), (2, "default", "snippet")]
    assert not anyio.run(call, {"mode": "di"}).isError
    assert passed[-1] == (None, "default", "di")
    for extra in ({"symbols": ["a", "b"]}, {"line": 2}, {"focus": "source"}, {"column": 1}):
        assert anyio.run(call, {"mode": "di", **extra}).isError
    for selectors in (["a"], ["a", "b"], ["a", "b", "c"]):
        compact = {"symbols": selectors, "mode": "compact"}
        assert not anyio.run(call, compact).isError
        assert passed[-1] == (None, "default", "compact")
        assert not anyio.run(call, {**compact, "focus": "source"}).isError
        assert passed[-1] == (None, "source", "compact")
        for extra in (
            {"symbols": ["a", "b", "c", "d"]},
            {"line": 2},
            {"focus": "structure"},
            {"column": 1},
        ):
            assert anyio.run(call, {**compact, **extra}).isError
    for size in range(4, 9):
        oversized = {"symbols": list("abcdefgh"[:size]), "mode": "compact", "focus": "source"}
        assert anyio.run(call, oversized).isError
    for selectors in (["a", "b"], ["a", "b", "c"]):
        path_args = {"symbols": selectors, "mode": "path"}
        assert not anyio.run(call, {**path_args, "focus": "source"}).isError
        assert passed[-1] == (None, "source", "path")
        assert anyio.run(call, {**path_args, "focus": "impact"}).isError
    assert anyio.run(call, {"symbols": ["a", "b", "c", "d"], "mode": "path"}).isError
    assert columns == [None] * len(passed)
    assert anyio.run(call, {"line": 2, "column": 1}).isError
    snippet = {"mode": "snippet", "line": 2}
    for invalid in (True, False, 6.0, 6.5, "6", "null", [6], None, 0, -1):
        assert anyio.run(call, {**snippet, "column": invalid}).isError, repr(invalid)
    assert not anyio.run(call, {**snippet, "column": 6}).isError
    assert columns == [None] * (len(passed) - 1) + [6]


def test_inline_java_is_host_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from synapse.mcp import tools
    from tests.core.navigation.test_inline_java import pair

    root = tmp_path.resolve()
    _, request, host, _ = pair(root)
    monkeypatch.setattr(tools, "_navigation_workspace", lambda path: root)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    plain, enabled = FastMCP("plain"), FastMCP("enabled")
    register_tools(plain, ToolProfile.DEFAULT, workspace=host)
    register_tools(enabled, ToolProfile.DEFAULT, workspace=host, inline_java=True)
    with pytest.raises(ValueError, match="first registration"):
        register_tools(plain, ToolProfile.DEFAULT, workspace=host, inline_java=True)

    async def inspect(server: FastMCP) -> str:
        blocks = await server.call_tool("synapse_inspect", {"symbols": list(request.symbols)})
        assert not isinstance(blocks, dict)
        (block,) = blocks
        return str(getattr(block, "text", ""))

    tools_by_name = {tool.name: tool for tool in anyio.run(enabled.list_tools)}
    assert "definition" not in json.dumps(
        tools_by_name["synapse_inspect"].inputSchema["properties"]["mode"]
    )
    assert anyio.run(plain.list_tools) == anyio.run(enabled.list_tools)
    assert _registered_names(enabled) == DEFAULT_TOOLS
    raw = anyio.run(inspect, plain)
    host.calls.assert_not_called()
    assert "javac_calls" not in json.loads(raw)
    assert len(json.loads(anyio.run(inspect, enabled))["javac_calls"]) == 2
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
    assert anyio.run(inspect, enabled) == raw


def test_java_definition_uses_current_approved_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from mcp.types import TextContent

    from synapse.mcp import tools
    from tests.core.navigation.test_java_call_target import COLUMN, project, published

    root = tmp_path.resolve()
    index, caller = project(root)
    with index.read_session() as reads:
        stable_id = reads.get_symbols_by_handles([caller])[caller].id
    host, snapshot, _ = published(root)
    host.path_languages = ("java",)
    host.provider = "javac"
    monkeypatch.setattr(tools, "ensure_navigation_ready", lambda path: path)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    server = FastMCP("java")
    register_tools(server, ToolProfile.DEFAULT, workspace=host)

    async def lookup() -> dict[str, object]:
        blocks = await server.call_tool(
            "synapse_inspect",
            dict(
                workspace_path=str(root),
                symbols=[stable_id],
                mode="definition",
                line=2,
                column=COLUMN,
            ),
        )
        assert not isinstance(blocks, dict)
        (block,) = blocks
        assert isinstance(block, TextContent)
        page: dict[str, object] = json.loads(block.text)
        return page

    hit = anyio.run(lookup)["definition"]
    assert isinstance(hit, dict) and hit["file"] == "Fees.java" and hit["line"] == 3
    host.current.return_value = None
    host.failure_reason = "pending"
    assert anyio.run(lookup)["definition_rejected"] == "pending"
    host.current.side_effect = [snapshot, None]
    assert anyio.run(lookup)["definition_rejected"] == "stale"
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
    assert anyio.run(lookup)["definition_rejected"] == "untrusted"
