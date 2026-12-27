"""Opt-in Swift definitions on the existing inspect tool."""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP
from mcp.types import TextContent

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.languages import missing_grammars
from synapse.core.semantics import Evidence, Location, SwiftPackage
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_file_path
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools
from tests.core.navigation.test_swift_definition import BINARY, SECOND, fact
from tests.core.navigation.test_swift_definition import package as package

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX SourceKit pilot")


def page(text: str) -> dict[str, Any]:
    body = dict(json.loads(text))
    assert body["payload_complete"] and body["coverage"] == {
        "scope": "saved-swift-definition",
        "exhaustive": False,
    }
    assert body["budget"]["budget_tokens"] == 2400 and len(text) <= 9600
    return body


@pytest.mark.parametrize("cli", [False, True])
def test_swift_over_stdio(package: Path, cli: bool) -> None:
    if "SWIFT_LSP" not in os.environ:
        pytest.skip("Set SWIFT_LSP to an approved SourceKit-LSP executable")
    script = """from pathlib import Path
import os,sys
from synapse.mcp.server import run
run(Path(sys.argv[1]),sourcekit_lsp=Path(os.environ["SWIFT_LSP"]))
"""

    async def session(approved: bool, *, missing: bool = False) -> str:
        env = dict(os.environ, _SYNAPSE_PROBE="1", XDG_CONFIG_HOME=str(package.parent / "config"))
        if not approved:
            env["SYNAPSE_TRUSTED_WORKSPACE"] = str(package.parent)
        enabled = approved and not missing
        command = ["-I", "-c", script, str(package)]
        if cli:
            env.pop("SYNAPSE_NO_IGNORE_BOOTSTRAP", None)
            command = [
                "-I",
                "-m",
                "synapse",
                "serve",
                "--workspace",
                str(package),
                "--swift-sourcekit-lsp",
                str(package.parent / "missing") if missing else env["SWIFT_LSP"],
            ]
        params = StdioServerParameters(
            command=sys.executable,
            args=command,
            env=env,
            cwd=package.parent,
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert set(tools) == {"synapse_orient", "synapse_inspect"}
            schema = tools["synapse_inspect"].inputSchema["properties"]
            assert set(schema) == {"symbols", "line", "focus", "mode", "column", "workspace_path"}
            modes = json.dumps(schema["mode"])
            assert '"swift"' not in modes
            assert ('"definition"' in modes) == enabled
            for released in ("default", "compact", "path", "snippet", "di"):
                assert f'"{released}"' in modes
            description = tools["synapse_inspect"].description or ""
            assert ("mode=definition" in description) == enabled

            async def call(tool: str, **kwargs: object) -> str:
                answer = await client.call_tool(tool, kwargs)
                assert not answer.isError and answer.structuredContent is None, answer
                (part,) = answer.content
                assert isinstance(part, TextContent)
                return part.text

            match = json.loads(await call("synapse_orient", terms=["quote"]))
            row = match["matches"][0]
            handle = row[match["match_fields"].index("h")] if "match_fields" in match else row["h"]
            plain = await call("synapse_inspect", symbols=[handle])
            assert "Rates.price(7)" in json.loads(plain)["symbols"][0]["src"]["text"]
            args = dict(symbols=[handle], mode="definition", line=1, column=SECOND)
            if not enabled:
                assert (await client.call_tool("synapse_inspect", args)).isError
                return plain
            for invalid in (
                {"mode": "swift"},
                {"workspace_path": str(package.parent)},
                {"focus": "source"},
                {"column": True},
                {"line": 0},
                {"symbols": [handle, handle]},
            ):
                assert (await client.call_tool("synapse_inspect", {**args, **invalid})).isError
            response = page(await call("synapse_inspect", **args))
            definition = response["definition"]
            assert definition["file"] == "East.swift" and definition["line"] == 3
            assert "{ 12 }" in definition["source"] and definition["role"] == "reference"
            target = json.loads(await call("synapse_inspect", symbols=[definition["h"]]))
            assert target["symbols"][0]["src"]["text"] == definition["source"]
            return plain

    async def replay() -> None:
        async with asyncio.timeout(100):
            baseline = await session(False)
            if cli:
                assert await session(True, missing=True) == baseline
            assert await session(True) == baseline
            assert not (package / ".synapseignore").exists()

    try:
        asyncio.run(replay())
    finally:
        request_watch_stop(package)
        assert wait_for_watch_to_stop(package)


def test_swift_scope_and_late_reply(package: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if "swift" in missing_grammars():
        pytest.skip("Swift grammar required")
    with (package / "Order.swift").open("a") as source:
        source.write("func neighbour() -> Int { 42 }\n")
    assert not index_workspace(package).failed_files
    with SymbolIndex(db_file_path(package), read_only=True).read_session() as reads:
        caller, other = reads.list_symbols_for_file("Order.swift")
    monkeypatch.setattr("synapse.mcp.tools.ensure_navigation_ready", lambda root: root)
    plain = FastMCP("plain")
    enabled = FastMCP("enabled")
    register_tools(plain, ToolProfile.DEFAULT)
    assert "definition" not in json.dumps(
        asyncio.run(plain.list_tools())[1].inputSchema["properties"]["mode"]
    )
    with pytest.raises(ValueError, match="first registration"):
        register_tools(plain, ToolProfile.DEFAULT, swift=(package, BINARY))
    register_tools(enabled, ToolProfile.DEFAULT, swift=(package, BINARY))
    with pytest.raises(ValueError, match="first registration"):
        register_tools(enabled, ToolProfile.DEFAULT, swift=(package.parent, BINARY))
    launches = []

    async def delayed(project: SwiftPackage, site: Location) -> Evidence:
        launches.append(site)
        (package / "Route.swift").write_text("typealias Rates = West\n")
        return fact(project, site)

    monkeypatch.setattr(SwiftPackage, "definition", delayed)

    async def check() -> None:
        args = dict(
            workspace_path=str(package),
            symbols=[symbol_handle(caller.id)],
            mode="definition",
            line=1,
            column=SECOND,
        )

        async def rejected(**other_args: object) -> str:
            result = await enabled.call_tool("synapse_inspect", {**args, **other_args})
            assert not isinstance(result, dict)
            (block,) = result
            assert isinstance(block, TextContent)
            response = page(block.text)
            assert "definition" not in response
            return str(response["definition_rejected"])

        assert await rejected(symbols=[other.id]) == "outside-symbol"
        assert await rejected(symbols=["absent"]) == "unknown-symbol"
        assert await rejected(column=SECOND + 1) == "unsupported-site"
        foreign = package / "Other.java"
        foreign.write_text("class Other {}")
        assert await rejected() == "unsupported-package"
        foreign.unlink()
        assert not launches
        assert await rejected() == "stale"
        assert len(launches) == 1
        monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
        assert await rejected() == "untrusted"
        assert len(launches) == 1

    asyncio.run(check())
