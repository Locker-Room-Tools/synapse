"""LuaLS activation and saved definition recovery over MCP."""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP
from mcp.types import TextContent

from synapse.cli.main import main
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools


@pytest.mark.skipif(os.name != "posix", reason="POSIX LuaLS")
@pytest.mark.parametrize("trust", [True, False])
def test_lua_activation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, trust: bool) -> None:
    root = tmp_path.resolve()
    (root / "app.lua").write_text("function total() return rates.price() end")
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root if trust else root.parent))
    args = [
        "serve",
        "--workspace",
        str(root),
        "--lua-ls",
        str(Path(sys.executable).resolve()),
        "--lua-source",
        "app.lua",
    ]
    with patch("synapse.cli.main.run") as run:
        assert main(args) == 0
    server = FastMCP("lua")
    register_tools(server, ToolProfile.DEFAULT, lua=run.call_args.kwargs["lua"])
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    assert set(tools) == {"synapse_orient", "synapse_inspect"}
    inspect = tools["synapse_inspect"]
    assert ('"definition"' in json.dumps(inspect.inputSchema["properties"]["mode"])) == trust
    assert ("Lua dot calls" in (inspect.description or "")) == trust


@pytest.mark.skipif(os.name != "posix", reason="POSIX LuaLS")
@pytest.mark.parametrize(
    ("caller_file", "module"), [("order.lua", "rates"), ("cli/order.lua", "lib.rates")]
)
def test_lua_stdio_recovery(tmp_path: Path, caller_file: str, module: str) -> None:
    if "LUA_LS" not in os.environ:
        pytest.skip("Set LUA_LS to an approved LuaLS executable")
    root = tmp_path.resolve() / "shop"
    root.mkdir()
    line = 'function total(n) local label = "📦" return rates.price(n) end'
    (root / caller_file).parent.mkdir(exist_ok=True)
    (root / caller_file).write_text(f'local rates = require "{module}"\n{line}\n', encoding="utf-8")
    target_file = module.replace(".", "/") + ".lua"
    target = root / target_file
    target.parent.mkdir(exist_ok=True)
    target.write_text("local r = {}\nfunction r.price(n) return n * 2 end\nreturn r\n")
    (root / "other.lua").write_text("local t = {}\nfunction t.price(n) return 0 end\nreturn t\n")

    async def session(expected: int | None) -> None:
        args = [
            "-I",
            "-m",
            "synapse",
            "serve",
            "--workspace",
            str(root),
            "--lua-ls",
            os.environ["LUA_LS"],
            "--lua-source",
            caller_file,
            "--lua-source",
            "other.lua",
        ]
        if expected is not None:
            args.extend(["--lua-source", target_file])
        params = StdioServerParameters(
            command=sys.executable,
            args=args,
            cwd=tmp_path,
            env=dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root), _SYNAPSE_PROBE="1"),
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                response = await client.call_tool(tool, kwargs)
                assert not response.isError, response
                (part,) = response.content
                assert isinstance(part, TextContent)
                return dict(json.loads(part.text))

            page = await call("synapse_orient", terms=["total"])
            row = page["matches"][0]
            handle = row[page["match_fields"].index("h")] if "match_fields" in page else row["h"]
            request = dict(
                symbols=[handle],
                mode="definition",
                line=2,
                column=line.encode().index(b"price") + 1,
            )
            page = await call("synapse_inspect", **request)
            assert page["coverage"] == {"scope": "saved-lua-definition", "exhaustive": False}
            if expected is None:
                assert page["definition_rejected"] == "unavailable"
                assert "definition" not in page
                return
            # A restarted server can capture the edit before the still-running watcher does.
            while expected == 3 and page.get("definition_rejected") == "stale":
                assert "definition" not in page
                await asyncio.sleep(0.5)
                page = await call("synapse_inspect", **request)
            hit = page["definition"]
            assert (hit["provider"], hit["file"], hit["line"]) == ("LuaLS", target_file, expected)
            opened = await call("synapse_inspect", symbols=[hit["h"]])
            assert "return n * 2" in opened["symbols"][0]["src"]["text"]
            if expected == 2:
                target.write_text("-- shifted\n" + target.read_text())
                stale = await call("synapse_inspect", **request)
                assert stale["definition_rejected"] == "stale"
                assert "definition" not in stale

    async def replay() -> None:
        async with asyncio.timeout(45):
            await session(None)
            await session(2)
            await session(3)

    try:
        asyncio.run(replay())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
