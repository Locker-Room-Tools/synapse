"""Dart SDK selection, withdrawal and retargeting through MCP stdio."""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop


@pytest.mark.skipif(
    os.name != "posix" or not os.getenv("SYNAPSE_TEST_DART"),
    reason="Set SYNAPSE_TEST_DART to the Dart executable on POSIX",
)
def test_prefixed_call(tmp_path: Path) -> None:
    root = tmp_path.resolve() / "shop"
    root.mkdir()
    caller = root / "main.dart"
    line = "int total() => api.price();"
    caller.write_text(f"import 'rates.dart' as api;\n{line}\n")
    (root / "rates.dart").write_text("int price() => 7;\n")
    (root / "other.dart").write_text("int price() => 5;\n")

    async def session(expected: str | None) -> None:
        args = [
            "-I",
            "-m",
            "synapse",
            "serve",
            "--workspace",
            str(root),
            "--dart",
            os.environ["SYNAPSE_TEST_DART"],
            "--dart-source",
            "main.dart",
            "--dart-source",
            "other.dart",
        ]
        if expected:
            args.extend(["--dart-source", "rates.dart"])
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
                symbols=[handle], mode="definition", line=2, column=line.index("price") + 1
            )
            page = await call("synapse_inspect", **request)
            while expected == "other.dart" and page.get("definition_rejected") == "stale":
                await asyncio.sleep(0.5)
                page = await call("synapse_inspect", **request)
            assert page["coverage"] == {"scope": "saved-dart-definition", "exhaustive": False}
            if not expected:
                assert page["definition_rejected"] == "unavailable" and "definition" not in page
                return
            hit = page["definition"]
            assert (hit["provider"], hit["file"], hit["line"]) == ("Dart SDK", expected, 1)
            opened = await call("synapse_inspect", symbols=[hit["h"]])
            assert (
                opened["symbols"][0]["src"]["text"].strip() == (root / expected).read_text().strip()
            )
            if expected == "rates.dart":
                caller.write_text(f"import 'other.dart' as api;\n{line}\n")
                stale = await call("synapse_inspect", **request)
                assert stale["definition_rejected"] == "stale" and "definition" not in stale

    async def replay() -> None:
        async with asyncio.timeout(60):
            await session(None)
            await session("rates.dart")
            await session("other.dart")

    try:
        asyncio.run(replay())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
