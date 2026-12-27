"""Saved clangd definitions through the two default tools."""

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
from mcp.types import TextContent

from synapse.cli.main import main
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX clangd")


@pytest.mark.parametrize(
    "flags",
    [
        ["--clangd", "server"],
        ["--clang-source", "app.c"],
        ["--clangd", "server", "--clang-source", "app.c", "--swift-sourcekit-lsp"],
        ["--clangd", "server", "--clang-source", "app.c", "--phpantom", "server"],
    ],
)
def test_incomplete_or_mixed(flags: list[str]) -> None:
    with patch("synapse.cli.main.run") as run:
        assert main(["serve", "--workspace", ".", *flags]) == 2
        run.assert_not_called()


@pytest.mark.parametrize("caller,header", [("order.c", "rates.h"), ("order.cpp", "rates.hpp")])
def test_clangd_stdio(tmp_path: Path, caller: str, header: str) -> None:
    if "CLANGD_LSP" not in os.environ:
        pytest.skip("Set CLANGD_LSP to an approved clangd executable")
    root = tmp_path.resolve() / "project"
    src = root / "src"
    src.mkdir(parents=True)
    line = "int total(int n) { /* 📦 */ return price(n); }"
    (src / caller).write_text(f'#include "{header}"\n{line}\n', encoding="utf-8")
    (src / header).write_text("#pragma once\nstatic inline int price(int n) { return n * 2; }\n")
    column = line.encode().index(b"price") + 1

    async def session(trust: bool, approve: bool) -> None:
        env = dict(
            os.environ, _SYNAPSE_PROBE="1", SYNAPSE_TRUSTED_WORKSPACE=str(root) if trust else ""
        )
        flags = ["--clangd", env["CLANGD_LSP"], "--clang-source", f"src/{caller}"]
        if approve:
            flags.extend(["--clang-source", f"src/{header}"])
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-m", "synapse", "serve", "--workspace", str(root), *flags],
            env=env,
            cwd=tmp_path,
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert set(tools) == {"synapse_orient", "synapse_inspect"}
            modes = json.dumps(tools["synapse_inspect"].inputSchema["properties"]["mode"])
            assert ('"definition"' in modes) == trust

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                answer = await client.call_tool(tool, kwargs)
                assert not answer.isError, answer
                (part,) = answer.content
                assert isinstance(part, TextContent)
                return dict(json.loads(part.text))

            match = await call("synapse_orient", terms=["total"])
            row = match["matches"][0]
            handle = row[match["match_fields"].index("h")] if "match_fields" in match else row["h"]
            plain = await call("synapse_inspect", symbols=[handle])
            assert "price(n)" in plain["symbols"][0]["src"]["text"]
            if not trust:
                return
            args = dict(symbols=[handle], mode="definition", line=2, column=column)
            page = await call("synapse_inspect", **args)
            assert page["coverage"] == {"scope": "saved-clangd-definition", "exhaustive": False}
            if not approve:
                assert page["definition_rejected"] == "unavailable"
                return
            hit = page["definition"]
            assert hit["file"] == f"src/{header}" and hit["provider"] == "clangd"
            target = await call("synapse_inspect", symbols=[hit["h"]])
            assert "return n * 2" in target["symbols"][0]["src"]["text"]
            (src / header).write_text("int price(int n) { return n; }\n")
            assert (await call("synapse_inspect", **args))["definition_rejected"] == "stale"

    async def replay() -> None:
        async with asyncio.timeout(45):
            await session(False, True)
            await session(True, False)
            await session(True, True)

    try:
        asyncio.run(replay())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
