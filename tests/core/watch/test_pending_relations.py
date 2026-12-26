"""One-hop coverage between filesystem detection and the watch commit."""

import asyncio
import json
import os
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

from synapse.core.index import (
    INDEX_WRITER_CONTRACT_VERSION,
    PENDING_REFRESH_KEY,
    SymbolIndex,
    symbol_handle,
)
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.watch import run_watch_foreground
from synapse.core.watch.reconcile import PollingSweep, _apply_batch, build_reconcile_batch
from synapse.core.watch.state import default_watch_status, write_watch_status
from synapse.core.watch.supervisor import WatchLock
from synapse.core.workspace import db_file_path

FLAG = "relations_index_only"
ORIGINAL = "from defs import alpha as run\n"
EDIT = "from defs import bravo as run\n"


@pytest.fixture
def project(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    root = tmp_path.resolve() / "project"
    root.mkdir()
    (root / "defs.py").write_text("def alpha(): return 1\ndef bravo(): return 2\n")
    (root / "bridge.py").write_text(ORIGINAL)
    (root / "client.py").write_text("from bridge import run\ndef use(): return run()\n")
    (root / "keep.py").write_text("from defs import alpha\ndef keep(): return alpha()\n")
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_file_path(root), read_only=True)
    return root, {
        s.name: symbol_handle(s.id)
        for file in ("defs.py", "client.py", "keep.py")
        for s in index.list_symbols_for_file(file)
    }


def inspect(root: Path, *handles: str, budget: int = 2400) -> str:
    index = SymbolIndex(db_file_path(root), read_only=True)
    request = InspectRequest(handles, token_budget=budget)
    reply = inspect_symbols(index, request, workspace_root=root)
    assert len(reply) <= budget * 4
    return reply


def test_overlapping_sweeps_and_empty_recovery(project: tuple[Path, dict[str, str]]) -> None:
    root, ids = project
    bridge = root / "bridge.py"
    before = [inspect(root, h) for h in ids.values()]
    assert not PollingSweep(30).poll(root)
    stat = bridge.stat()
    bridge.write_text(EDIT)
    os.utime(bridge, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert [inspect(root, h) for h in ids.values()] == before
    old, _, first = build_reconcile_batch(root, publish=True)
    bridge.write_text(EDIT + "# second edit\n")
    new, _, second = build_reconcile_batch(root, publish=True)
    assert old.refresh_id != new.refresh_id
    with pytest.raises(RuntimeError, match="Superseded"):
        _apply_batch(root, old, first)
    for h, raw in zip(ids.values(), before, strict=True):
        page = json.loads(inspect(root, h))
        assert page["coverage"].pop(FLAG) == "pending"
        assert page["coverage"] == json.loads(raw)["coverage"]
        assert page["symbols"] == json.loads(raw)["symbols"]
    compact = InspectRequest((ids["alpha"], ids["bravo"]), mode="compact")
    reader = SymbolIndex(db_file_path(root), read_only=True)
    assert (
        json.loads(inspect_symbols(reader, compact, workspace_root=root))["coverage"][FLAG]
        == "pending"
    )
    small = json.loads(inspect(root, *ids.values(), budget=500))
    assert small["coverage"][FLAG] == "pending"
    with reader.read_session() as reads:
        assert reads.get_meta(PENDING_REFRESH_KEY) == new.refresh_id
        _apply_batch(root, new, second)
        assert reads.get_meta(PENDING_REFRESH_KEY) == new.refresh_id
    assert FLAG not in inspect(root, ids["use"])
    with pytest.raises(RuntimeError, match="Superseded"):
        _apply_batch(root, old, first)
    assert json.loads(inspect(root, ids["use"]))["symbols"][0]["callees"][0][0] == ids["bravo"]
    bridge.unlink()
    removed, _, _ = build_reconcile_batch(root, publish=True)
    assert removed.remove_paths == ["bridge.py"]
    assert FLAG in inspect(root, ids["bravo"])
    bridge.write_bytes(second["bridge.py"][0])
    assert not PollingSweep(30).poll(root)
    assert FLAG not in inspect(root, ids["bravo"])


def test_failed_commit_and_restart(project: tuple[Path, dict[str, str]]) -> None:
    root, ids = project
    index = SymbolIndex(db_file_path(root))
    with index.transaction() as connection:
        connection.execute(
            "CREATE TRIGGER fail_edit BEFORE UPDATE ON files "
            "BEGIN SELECT RAISE(ABORT,'rollback'); END"
        )
    (root / "bridge.py").write_text(EDIT)
    with pytest.raises(sqlite3.IntegrityError, match="rollback"):
        PollingSweep(30).poll(root)
    page = json.loads(inspect(root, ids["use"]))
    assert page["coverage"][FLAG] == "pending"
    assert page["symbols"][0]["callees"][0][0] == ids["alpha"]
    with index.transaction() as connection:
        connection.execute("DROP TRIGGER fail_edit")
    run_watch_foreground(root, once=True)
    assert FLAG not in inspect(root, ids["use"])
    assert json.loads(inspect(root, ids["bravo"]))["symbols"][0]["callers"][0][0] == ids["use"]


def test_pending_stdio(project: tuple[Path, dict[str, str]]) -> None:
    root, ids = project
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "synapse", "serve", "--workspace", str(root)],
        env=dict(os.environ, _SYNAPSE_PROBE="1"),
    )

    async def session() -> None:
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            assert {tool.name for tool in (await client.list_tools()).tools} == {
                "synapse_orient",
                "synapse_inspect",
            }

            async def fetch(name: str) -> str:
                reply = await client.call_tool("synapse_inspect", {"symbols": [ids[name]]})
                assert not reply.isError
                (block,) = reply.content
                assert isinstance(block, TextContent)
                assert block.text == inspect(root, ids[name])
                return block.text

            clean = await fetch("bravo")
            assert FLAG not in clean
            (root / "bridge.py").write_text(EDIT)
            assert await fetch("bravo") == clean
            batch, _, data = build_reconcile_batch(root, publish=True)
            for name in ids:
                assert json.loads(await fetch(name))["coverage"][FLAG] == "pending"
            _apply_batch(root, batch, data)
            for name, group, expected in (
                ("use", "callees", "bravo"),
                ("bravo", "callers", "use"),
                ("alpha", "callers", "keep"),
            ):
                page = json.loads(await fetch(name))
                assert FLAG not in page["coverage"]
                assert [row[0] for row in page["symbols"][0][group]] == [ids[expected]]

    # This process owns the watch lock and drives each sweep boundary explicitly.
    with WatchLock(root):
        status = default_watch_status(root)
        write_watch_status(
            root,
            replace(
                status,
                running=True,
                pid=os.getpid(),
                writer_contract_version=INDEX_WRITER_CONTRACT_VERSION,
            ),
        )
        try:
            asyncio.run(session())
        finally:
            write_watch_status(root, status)


def test_pending_neutral_and_partial_groups(
    project: tuple[Path, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from synapse.core.watch import worker

    root, ids = project
    bases = root / "bases.py"
    bases.write_text("class Alpha: pass\nclass Bravo: pass\n")
    child = root / "child.py"
    child.write_text("from bases import Alpha, Bravo\nclass Child(Alpha): pass\n")
    for n in range(16):
        (root / f"use{n}.py").write_text(f"from defs import alpha\ndef use{n}(): return alpha()\n")
    assert PollingSweep(30).poll(root)
    index = SymbolIndex(db_file_path(root), read_only=True)
    bases_by_name = {s.name: symbol_handle(s.id) for s in index.list_symbols_for_file(bases.name)}
    old = bases_by_name["Alpha"]
    new = bases_by_name["Bravo"]
    original = inspect(root, ids["alpha"])
    child.write_text("from bases import Alpha, Bravo\nclass Child(Bravo): pass\n")
    observed: list[dict[str, Any]] = []

    def during_write(
        path: Path, writer: sqlite3.Connection, paths: set[str], languages: list[str]
    ) -> None:
        assert writer.in_transaction and path == root
        # A separate reader must still see the warning and the old references.
        for h in (old, new, ids["alpha"]):
            observed.append(json.loads(inspect(root, h)))

    monkeypatch.setattr(worker, "prepare_seed_stamp", during_write)
    assert PollingSweep(30).poll(root)
    previous, empty, partial = observed
    for page in observed:
        assert page["coverage"][FLAG] == "pending"
        assert not page["coverage"]["exhaustive"]
    assert previous["symbols"][0]["refs_in"] and "callers" not in previous["symbols"][0]
    assert "refs_in" not in empty["symbols"][0]
    assert (
        partial["coverage"]["relations_omitted"]
        == json.loads(original)["coverage"]["relations_omitted"]
        > 0
    )
    assert inspect(root, ids["alpha"]) == original
    assert json.loads(inspect(root, new))["symbols"][0]["refs_in"]
    assert "refs_in" not in json.loads(inspect(root, old))["symbols"][0]
