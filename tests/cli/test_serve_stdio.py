"""Opt-in replay with the actual CLI and externally staged Go and TypeScript tools."""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_root


@pytest.mark.slow
def test_approved_pair_over_stdio(tmp_path: Path) -> None:
    helper = os.getenv("SYNAPSE_TEST_GO_HELPER")
    compiler = os.getenv("SYNAPSE_TEST_TYPESCRIPT")
    if not helper or not compiler:
        pytest.skip("Set SYNAPSE_TEST_GO_HELPER and SYNAPSE_TEST_TYPESCRIPT for live verification")
    data = data_root()
    (data / "bin").mkdir(parents=True)
    shutil.copy2(helper, data / "bin/synapse-go")
    shutil.copytree(compiler, data / "typescript/node_modules/typescript")
    shutil.copy2(Path(__file__).parents[2] / "backends/typescript/calls.cjs", data / "typescript")
    root = tmp_path.resolve() / "project"
    root.mkdir()
    (root / "go.mod").write_text("module example.org/parcel\n\ngo 1.24.0\n")
    (root / "parcel.go").write_text(
        "package parcel\nfunc GoStart() int { return GoLeaf() }\nfunc GoLeaf() int { return 7 }\n"
    )
    (root / "tsconfig.json").write_text('{"compilerOptions":{"types":[]},"files":["ship.ts"]}')
    (root / "ship.ts").write_text(
        "export function tsStart() { return tsLeaf() }\nexport function tsLeaf() { return 7 }\n"
    )
    names = ["GoStart", "GoLeaf", "tsStart", "tsLeaf"]

    baseline: dict[str, dict[str, Any]] = {}

    async def session(grant: Path | None, approve: bool, missing: str | None = None) -> None:
        env = dict(os.environ, _SYNAPSE_PROBE="1", SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        env.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
        if grant:
            env["SYNAPSE_TRUSTED_WORKSPACE"] = str(grant)
        args = ["-I", "-m", "synapse", "serve", "--workspace", str(root)]
        if approve:
            args.extend(["--approve-manifest", "go.mod", "--approve-manifest", "tsconfig.json"])
        params = StdioServerParameters(command=sys.executable, args=args, env=env, cwd=tmp_path)
        log = tmp_path / "stderr.log"
        with log.open("w") as errlog:
            async with (
                stdio_client(params, errlog=errlog) as streams,
                ClientSession(*streams) as client,
            ):
                await check(client, grant, approve, missing)
        warnings = log.read_text()
        if grant != root and approve:
            assert "Check SYNAPSE_TRUSTED_WORKSPACE" in warnings
        elif missing:
            languages = "go" if missing == "go/packages" else "tsx, typescript"
            assert f"Verified paths unavailable for {languages} in this server" in warnings
        else:
            assert "Verified paths unavailable" not in warnings

    async def check(
        client: ClientSession, grant: Path | None, approve: bool, missing: str | None
    ) -> None:
        await client.initialize()
        assert {t.name for t in (await client.list_tools()).tools} == {
            "synapse_orient",
            "synapse_inspect",
        }

        async def call(tool: str, **kwargs: object) -> dict[str, Any]:
            reply = await client.call_tool(tool, kwargs)
            assert not reply.isError
            (item,) = reply.content
            assert isinstance(item, TextContent)
            assert len(item.text) <= (3200 if tool == "synapse_orient" else 9600)
            result: dict[str, Any] = json.loads(item.text)
            return result

        page = await call("synapse_orient", terms=names)
        fields = page["match_fields"]
        handles = {row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]}
        go = [handles[n] for n in names[:2]]
        ts = [handles[n] for n in names[2:]]
        for keys, provider in ((go, "go/packages"), (ts, "TypeScript")):
            while True:
                path = await call("synapse_inspect", symbols=keys, mode="path", focus="source")
                coverage = path["coverage"]
                if not approve or grant != root:
                    assert coverage["scope"] == "indexed-exact-scoped-calls"
                    if approve:
                        assert path == baseline[provider]
                    else:
                        baseline[provider] = path
                    break
                assert coverage["scope"] == "verified-backend-calls"
                if provider == missing:
                    assert path["status"] == "unavailable", path
                    assert not {"nodes", "hops", "src"}.intersection(path)
                    break
                if path["status"] == "found":
                    assert coverage["provider"] == provider and path["src"]
                    assert [node["h"] for node in path["nodes"]] == keys
                    assert [hop["res"] for hop in path["hops"]] == ["backend"]
                    break
                assert coverage.get("reason") == "pending" or path["status"] == "stale", path
                await asyncio.sleep(0.1)
        if approve and grant == root:
            for keys in ([go[0], ts[1]], [go[0], ts[0], go[1]]):
                mixed = await call("synapse_inspect", symbols=keys, mode="path")
                assert mixed["status"] == "unavailable"
                assert not {"nodes", "hops", "src"}.intersection(mixed)

    async def replay() -> None:
        async with asyncio.timeout(60):
            await session(root, False)
            await session(root, True)
            await session(None, True)
            await session(root.parent, True)
            (data / "bin/synapse-go").unlink()
            await session(root, True, "go/packages")
            shutil.copy2(helper, data / "bin/synapse-go")
            (data / "typescript/calls.cjs").unlink()
            await session(root, True, "TypeScript")

    try:
        asyncio.run(replay())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
