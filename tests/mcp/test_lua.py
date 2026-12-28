"""Only a trusted Lua server advertises definition mode."""

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from mcp.server.fastmcp import FastMCP

from synapse.cli.main import main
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
