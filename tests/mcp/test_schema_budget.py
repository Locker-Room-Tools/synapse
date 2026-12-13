"""The default MCP surface is exactly two tools within a hard schema token budget.

Iteration 6 baseline: five tools at roughly 1,507 estimated tokens. The
navigation surface must stay at or under 800 estimated tokens for the wire
schema an agent loads on every session (names, descriptions, input schemas).
"""

import json
from inspect import cleandoc

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.types import Tool

from synapse.core.navigation import estimate_tokens
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools

SCHEMA_TOKEN_BUDGET = 800


def _default_tools() -> list[Tool]:
    server = FastMCP("schema-probe")
    register_tools(server, ToolProfile.DEFAULT)
    return list(anyio.run(server.list_tools))


def _default_schema() -> tuple[int, str]:
    tools = _default_tools()
    serialized = json.dumps(
        [
            {
                "name": tool.name,
                "description": tool.description,
                "inputSchema": tool.inputSchema,
            }
            for tool in tools
        ],
        separators=(",", ":"),
        sort_keys=True,
        ensure_ascii=False,
    )
    return len(tools), serialized


def test_default_schema_is_exactly_two_tools_within_budget() -> None:
    tool_count, serialized = _default_schema()
    assert tool_count == 2
    assert estimate_tokens(serialized) <= SCHEMA_TOKEN_BUDGET, (
        f"default tool schema is {estimate_tokens(serialized)} estimated tokens; "
        f"budget is {SCHEMA_TOKEN_BUDGET}"
    )


def test_navigation_schema_offers_no_budget_override() -> None:
    """No token_budget knob is advertised, so it cannot be reflexively maximized."""
    tools = _default_tools()

    assert {tool.name for tool in tools} == {"synapse_orient", "synapse_inspect"}
    for tool in tools:
        assert tool.description and tool.description == cleandoc(tool.description)
        properties = tool.inputSchema.get("properties", {})
        assert "token_budget" not in properties, f"{tool.name} still exposes token_budget"
        assert "token_budget" not in (tool.description or "")


def test_inspect_coordinates_are_optional_and_positive_without_a_null_default() -> None:
    schema = next(t.inputSchema for t in _default_tools() if t.name == "synapse_inspect")
    for name in ("line", "column"):
        coordinate = schema["properties"][name]
        assert name not in schema["required"]
        assert coordinate["type"] == "integer"
        assert coordinate["exclusiveMinimum"] == 0
        assert "default" not in coordinate
