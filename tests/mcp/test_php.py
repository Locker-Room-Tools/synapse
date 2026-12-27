"""Saved Composer definitions through the CLI and the two default tools."""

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
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_php_use
from synapse.core.semantics import PhpPackage
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_file_path
from tests.core.semantics.test_php import BINARY, CALLER, START, TARGET
from tests.core.semantics.test_php import project as project

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX PHPantom")


@pytest.mark.parametrize(
    "flags",
    [
        ["--phpantom", "server"],
        ["--php-source", CALLER],
        ["--php-source-dir", "src"],
        ["--phpantom", "server", "--php-source-dir", "src", "--php-source", CALLER],
        ["--phpantom", "server", "--php-source-dir", "src", "--php-source-dir", "src"],
        ["--php-source", CALLER, "--phpantom", "server", "--swift-sourcekit-lsp"],
    ],
)
def test_incomplete_or_mixed(flags: list[str]) -> None:
    with patch("synapse.cli.main.run") as run:
        assert main(["serve", "--workspace", ".", *flags]) == 2
        run.assert_not_called()


def test_saved_lookup(project: Path) -> None:
    (project / "Other.php").write_text("<?php class Other {}")
    assert not index_workspace(project).failed_files
    package = PhpPackage.capture(project, BINARY, (CALLER, TARGET))
    with SymbolIndex(db_file_path(project), read_only=True).read_session() as reads:
        caller = next(s for s in reads.list_symbols_for_file(CALLER) if s.name == "quote")
    handle = symbol_handle(caller.id)
    pos = {"line": 0, "character": package.files[TARGET].index(b"price")}

    async def reply(root: Path, *args: object, **kwargs: object) -> object:
        return {"uri": (root / TARGET).as_uri(), "range": {"start": pos, "end": pos}}

    with patch("synapse.core.semantics.php.request_definition", side_effect=FileNotFoundError):
        page = asyncio.run(inspect_php_use(package, handle, 1, START + 1))
        assert json.loads(page)["definition_rejected"] == "unavailable"

    with patch("synapse.core.semantics.php.request_definition", reply):

        def lookup(column: int) -> dict[str, Any]:
            return dict(json.loads(asyncio.run(inspect_php_use(package, handle, 1, column))))

        assert lookup(START + 2)["definition_rejected"] == "unsupported-site"
        assert lookup(START + 1)["definition"]["file"] == TARGET
        (project / TARGET).write_bytes(package.files[TARGET] + b" ")
        assert lookup(START + 1)["definition_rejected"] == "stale"


@pytest.mark.parametrize("directory", [False, True])
def test_php_over_stdio(project: Path, directory: bool) -> None:
    if "PHP_LSP" not in os.environ:
        pytest.skip("Set PHP_LSP to an approved PHPantom executable")

    source = (project / CALLER).read_text().replace("return", "/* 📦 */ return")
    (project / CALLER).write_text(source, encoding="utf-8")
    column = source.encode().index(b"price") + 1

    async def session(binary: str, trusted: bool) -> None:
        env = dict(os.environ, _SYNAPSE_PROBE="1", XDG_CONFIG_HOME=str(project.parent / "config"))
        if not trusted:
            env.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-I",
                "-m",
                "synapse",
                "serve",
                "--workspace",
                str(project),
                "--phpantom",
                binary,
                *(
                    ["--php-source-dir", "src/"]
                    if directory
                    else ["--php-source", CALLER, "--php-source", TARGET]
                ),
            ],
            env=env,
            cwd=project.parent,
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert set(tools) == {"synapse_orient", "synapse_inspect"}
            modes = json.dumps(tools["synapse_inspect"].inputSchema["properties"]["mode"])
            enabled = trusted and binary == os.environ["PHP_LSP"]
            assert ('"definition"' in modes) == enabled

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                answer = await client.call_tool(tool, kwargs)
                assert not answer.isError, answer
                (part,) = answer.content
                assert isinstance(part, TextContent)
                return dict(json.loads(part.text))

            match = await call("synapse_orient", terms=["quote"])
            row = match["matches"][0]
            handle = row[match["match_fields"].index("h")] if "match_fields" in match else row["h"]
            plain = await call("synapse_inspect", symbols=[handle])
            assert "Rates::price()" in plain["symbols"][0]["src"]["text"]
            if not enabled:
                return
            args = dict(symbols=[handle], mode="definition", line=1, column=column)
            page = await call("synapse_inspect", **args)
            assert page["coverage"] == {"scope": "saved-php-definition", "exhaustive": False}
            hit = page["definition"]
            assert hit["file"] == TARGET and hit["provider"] == "phpantom"
            target = await call("synapse_inspect", symbols=[hit["h"]])
            assert "return 7" in target["symbols"][0]["src"]["text"]
            if directory:
                (project / "src/NewItem.php").write_bytes(b"<?php namespace App; class NewItem {}")
                assert (await call("synapse_inspect", **args))["definition_rejected"] == "stale"
                return
            manifest = project / "composer.json"
            manifest.write_bytes(manifest.read_bytes() + b" ")
            assert (await call("synapse_inspect", **args))["definition_rejected"] == "stale"

    async def replay() -> None:
        async with asyncio.timeout(45):
            await session(os.environ["PHP_LSP"], False)
            await session(str(project.parent / "missing"), True)
            await session(os.environ["PHP_LSP"], True)

    try:
        asyncio.run(replay())
    finally:
        request_watch_stop(project)
        assert wait_for_watch_to_stop(project)
