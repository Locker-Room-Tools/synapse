"""Exercise the research transport across the actual stdio boundary."""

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

from research.navigation.test_change_impact import _commit, _git
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET, estimate_tokens


async def _call(session: ClientSession, **params: Any) -> dict[str, Any]:
    result = await session.call_tool("synapse_review", params)
    assert not result.isError and result.structuredContent is None
    assert len(result.content) == 1 and isinstance(result.content[0], TextContent)
    raw = result.content[0].text
    assert estimate_tokens(raw) <= INSPECT_DEFAULT_TOKEN_BUDGET
    reply: dict[str, Any] = json.loads(raw)
    assert reply["coverage"]["exhaustive"] is False
    assert reply["payload_complete"] is False
    return reply


async def _exercise(root: Path, target: Path) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "research.navigation.review_mcp", str(root)],
        cwd=Path(__file__).resolve().parents[2],
    )
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        assert [tool.name for tool in tools] == ["synapse_review"]
        assert set(tools[0].inputSchema["properties"]) == {"page", "snapshot", "selectors"}
        first = await _call(session)
        assert first["symbols"][0][2] == "dense"
        assert first["direct"]
        cursor = next(iter(first["next_symbols"].values()))
        following = await _call(session, page=cursor)
        assert following["symbols"][0][2] not in {symbol[2] for symbol in first["symbols"]}
        follow = await _call(session, page=cursor, snapshot=following["snapshot"], selectors=["0"])
        assert following["symbols"][0][2] in follow["rows"][0]["source"]["after"]["lines"][0][1]
        assert "rejected" in await _call(session, snapshot=following["snapshot"], selectors=["0"])
        snap = first["snapshot"]
        opened = await _call(session, snapshot=snap, selectors=["0"])
        after = opened["rows"][0]["source"]["after"]
        assert after["remaining"] and after["next"] == after["lines"][-1][0] + 1
        query = ["0:after:4098"]
        last = await _call(session, snapshot=snap, selectors=query)
        assert last["rows"][0]["source"]["after"]["lines"] == [[4098, "b\n"]]
        assert last == await _call(session, snapshot=snap, selectors=query)
        assert "rejected" in await _call(session, snapshot="0" * 24, selectors=query)
        assert "rejected" in await _call(session, snapshot=snap, selectors=["0"] * 9)
        assert "rejected" in await _call(session, selectors=["0"])
        assert "rejected" in await _call(session, page="invalid")
        target.write_text("def dense(): return None\n")
        assert "rejected" in await _call(session, snapshot=snap, selectors=query)
        assert (await _call(session))["rejected"] == "checkout changed, restart review"


@pytest.mark.skipif(os.name != "posix", reason="POSIX Git process groups only")
def test_stdio_checkout(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    target = tmp_path / "dense.py"
    start = 'def dense():\n    return """\n'
    target.write_text(start + "a\n" * 4096 + '"""\n')
    (tmp_path / "test_dense.py").write_text("from dense import dense\ndef test_dense(): dense()\n")
    _commit(tmp_path)
    target.write_text(start + "b\n" * 4096 + '"""\n')
    (tmp_path / "other.py").write_text("".join(f"def later_{i}(): pass\n" for i in range(140)))
    before = _git(tmp_path, "status", "--porcelain")
    asyncio.run(_exercise(tmp_path, target))
    assert _git(tmp_path, "status", "--porcelain") == before
