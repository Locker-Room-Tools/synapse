"""Exercise the research transport across the actual stdio boundary."""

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

from research.navigation import review_mcp
from research.navigation.test_change_impact import _commit, _git
from synapse.core.indexing import index_workspace
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET, estimate_tokens
from synapse.core.workspace import data_dir_path, db_file_path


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


@pytest.mark.skipif(os.name != "posix", reason="POSIX Git process groups only")
def test_reuse_reconciles_then_revalidates_unchanged_witness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    module = root / "lib.py"
    witness = root / "test_lib.py"
    module.write_text("def f(): return 1\n")
    witness.write_text("from lib import f\ndef test_f(): f()\n")
    _commit(root)
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "donor"))
    monkeypatch.delenv("SYNAPSE_WORKTREE_REUSE", raising=False)
    index_workspace(root, force=True)
    donor = data_dir_path(root)
    original = db_file_path(root)
    contents = original.read_bytes()
    module.write_text("def f(): return 2\n")

    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "private"))
    session = review_mcp.ReviewSession(root, "HEAD", donor)
    assert not db_file_path(root).exists()
    with patch.object(review_mcp, "index_workspace", wraps=index_workspace) as build:
        first = json.loads(review_mcp._reply(session, None, None, None))
        assert first["direct"]
        build.assert_called_once_with(root, force=False)
    with patch.object(review_mcp, "impact", side_effect=AssertionError):
        opened = json.loads(review_mcp._reply(session, None, first["snapshot"], ["0"]))
        assert opened["rows"][0]["source"]["after"]["lines"] == [[1, "def f(): return 2\n"]]
        # Hold discovery constant to exercise the witness hash independently.
        with patch.object(review_mcp, "_checkout", return_value=session.checkout):
            witness.write_text("def test_f(): pass\n")
            rejected = json.loads(review_mcp._reply(session, None, first["snapshot"], ["0"]))
            assert rejected["rejected"] == "checkout changed, restart review"
    assert session.cached is None
    assert original.read_bytes() == contents


@pytest.mark.skipif(os.name != "posix", reason="POSIX Git process groups only")
def test_invalid_request_does_not_start_index(tmp_path: Path) -> None:
    session = review_mcp.ReviewSession(tmp_path, "HEAD", None)
    with patch.object(review_mcp, "index_workspace", side_effect=AssertionError):
        assert "rejected" in json.loads(review_mcp._reply(session, None, None, ["0"]))
    assert session.index is None
