"""Replay a separately installed Synapse wheel on a temporary trusted Go module."""

import asyncio
import json
import os
import shutil
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tiktoken import get_encoding

from research.navigation import native19
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import group_exists, save
from synapse.core.watch import read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_root, db_file_path
from synapse.mcp.instructions import SERVER_INSTRUCTIONS


@asynccontextmanager
async def session(
    python: Path, root: Path, grant: Path | None, enabled: bool, *, entry: Path | None = None
) -> AsyncIterator[ClientSession]:
    env = dict(os.environ, _SYNAPSE_PROBE="1")
    env.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
    if grant:
        env["SYNAPSE_TRUSTED_WORKSPACE"] = str(grant)
    launch = [str(entry)] if entry else ["-m", "synapse"]
    params = StdioServerParameters(
        command=str(python),
        args=["-I", *launch, "serve", "--workspace", str(root)],
        cwd=root.parent,
        env=env,
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        instructions = (await client.initialize()).instructions or ""
        if enabled:
            assert instructions.startswith(SERVER_INSTRUCTIONS)
            assert all(x in instructions for x in ("verified-backend-calls", "stale", "structural"))
            encode = get_encoding("o200k_base").encode
            print("instruction delta", len(encode(instructions)) - len(encode(SERVER_INSTRUCTIONS)))
        else:
            assert instructions == SERVER_INSTRUCTIONS
        assert {t.name for t in (await client.list_tools()).tools} == {
            "synapse_orient",
            "synapse_inspect",
        }
        yield client


async def route(client: ClientSession, keys: list[str]) -> str:
    async with asyncio.timeout(30):
        while True:
            result = json.loads(
                await call(client, None, symbols=[keys[0], keys[-1]], mode="path", focus="source")
            )
            coverage = result["coverage"]
            assert coverage["scope"] == "verified-backend-calls"
            if result["status"] not in ("unavailable", "stale"):
                break
            assert not {"src", "nodes", "hops"}.intersection(result)
            await asyncio.sleep(0.035)
    assert result["status"] == "found" and result["src"], result
    assert [n["h"] for n in result["nodes"]] == keys
    assert coverage["provider"] == "go/packages" and all(
        h["res"] == "backend" for h in result["hops"]
    )
    return str(coverage["generation"])


async def exercise(python: Path, binary: Path, uuid: Path, base: Path) -> None:
    real = base / "uuid"
    shutil.copytree(uuid, real)
    real.chmod(0o700)
    root = base / "module"
    native19.fixture(root)
    helper = data_root() / "bin" / "synapse-go"
    helper.parent.mkdir(parents=True)
    try:
        async with session(python, root, root, False) as missing:
            page = await call(missing, None, terms=["main", "direct", "Run"])
        helper.write_text('#!/bin/sh\necho \'{"Protocol":"old"}\'\n')
        helper.chmod(0o700)
        async with session(python, root, root, False) as old:
            assert await call(old, None, terms=["main", "direct", "Run"]) == page
        shutil.copy(binary, helper)
        async with session(python, root, base, False) as wrong:
            assert await call(wrong, None, terms=["main", "direct", "Run"]) == page
        print("missing, incompatible and parent grant structural")
        assert not db_file_path(real).exists()
        async with session(python, real, real, True) as cold:
            data = orient_handles(await call(cold, None, terms=["NewString", "NewRandom"]))
            pair = [data["NewString", "version4.go", 21], data["NewRandom", "version4.go", 39]]
            original_generation = await route(cold, pair)
            save(real / "go.mod", "module example.local/renamed\n")
            assert await route(cold, pair) != original_generation
            print("cold uuid NewString -> NewRandom and manifest-only rename")
        async with session(python, root, None, False) as plain:
            keys = orient_handles(page)
            blue = [
                keys["main", "main.go", 8],
                keys["direct", "main.go", 5],
                keys["Run", native19.METHODS, 7],
            ]
            green = [*blue[:2], keys["Run", native19.METHODS, 8]]

            async def structural() -> str:
                return await call(plain, None, symbols=blue[::2], mode="path")

            baseline = await structural()
            assert json.loads(baseline)["coverage"]["scope"] == "indexed-exact-scoped-calls"
            async with session(python, root, root, True) as active:
                assert (await active.list_tools()).tools == (await plain.list_tools()).tools
                assert await call(active, None, terms=["main", "direct", "Run"]) == page
                assert await call(active, None, symbols=blue[:1]) == await call(
                    plain, None, symbols=blue[:1]
                )
                first = await route(active, blue)
                assert await structural() == baseline
                factory = root / native19.FACTORY
                original = factory.read_text()
                start = monotonic()
                save(factory, original.replace("Blue", "Green"))
                while True:
                    entries = orient_handles(await call(plain, None, terms=["Make"]))
                    handle = entries.get(("Make", native19.FACTORY, 3))
                    if handle and "Make() Green" in await call(
                        plain, None, symbols=[handle], focus="source"
                    ):
                        break
                    await asyncio.sleep(0.02)
                source = native19.elapsed(start)
                second = await route(active, green)
                print("edit source and verified ms", source, native19.elapsed(start))
                assert (
                    json.loads(await call(active, None, symbols=blue[::2], mode="path"))["status"]
                    == "not-found"
                )
                extra = root / "extra.go"
                save(extra, "package main\nfunc extra(){ direct() }\n")
                added = await route(active, green)
                extra.unlink()
                removed = await route(active, green)
                for name in ("go.mod", "main.go"):
                    path = root / name
                    save(path, path.read_text().replace(native19.MODULE, "example.local/other"))
                changed = await route(active, green)
                save(factory, original.replace("Blue", "Missing"))
                for _ in range(12):
                    gap = json.loads(await call(active, None, symbols=green[::2], mode="path"))
                    assert gap["status"] == "unavailable" and not {
                        "nodes",
                        "hops",
                        "src",
                    }.intersection(gap)
                    await asyncio.sleep(0.06)
                save(factory, original)
                recovered = await route(active, blue)
                assert len({first, second, added, removed, changed, recovered}) == 6
                print("six generations including recovery after invalid code")
            assert read_watch_status(root).running
            assert await structural() == baseline
            print("structural parity after trusted disconnect")
            helper.rename(helper.with_name("real"))
            helper.write_text(
                '#!/bin/sh\nif [ "$1" = "--info" ]; then exec ./real --info; fi\n'
                'echo "$$" > worker.pid\nexec /bin/sleep 60\n'
            )
            helper.chmod(0o700)
            async with session(python, root, root, True) as stalled:
                marker = helper.with_name("worker.pid")
                async with asyncio.timeout(5):
                    while not marker.exists() or not marker.read_text().strip():
                        await asyncio.sleep(0.02)
                pid = int(marker.read_text())
                assert group_exists(pid)
                pending = json.loads(await call(stalled, None, symbols=blue[::2], mode="path"))
                assert pending["status"] == "unavailable"
                assert await structural() == baseline
            assert not group_exists(pid)
            assert await structural() == baseline
            print("disconnect cancelled stalled description and preserved peer")
    finally:
        for folder in (root, real):
            request_watch_stop(folder)
            assert wait_for_watch_to_stop(folder)


async def run() -> None:
    python, binary, uuid = [Path(arg).absolute() for arg in sys.argv[1:]]
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WATCH_EVENTS="1",
        ):
            async with asyncio.timeout(120):
                await exercise(python, binary, uuid, base)


if __name__ == "__main__":
    asyncio.run(run())
