"""Installed stdio replay for compiler-selected TypeScript project inputs."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route, unavailable
from research.navigation.native38 import (
    BAD,
    CLIENT,
    CONFIG,
    IMPORT,
    MANIFEST,
    PACKAGE,
    TYPES,
    compiler,
)
from research.navigation.native41 import bundler
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop


async def run(base: Path, cache: Path) -> None:
    python = cache / "cycle42/venv/bin/python"
    modules = cache / "cycle31/tools/node_modules"
    tsc = modules / "typescript/lib/tsc.js"
    tools = base / "data/typescript"
    shutil.copytree(modules / "typescript", tools / "node_modules/typescript")
    helper = tools / "calls.cjs"
    root, other = base / "large", base / "bundler"
    (root / "src").mkdir(parents=True)
    (root / CLIENT).write_text(IMPORT)
    (root / MANIFEST).write_text(CONFIG)
    package = root / "package.json"
    package.write_text('{"type":"commonjs"}')
    shutil.copytree(modules, root / "node_modules")
    codec = root / "node_modules" / PACKAGE
    alternate = codec / "types/alternate.d.cts"
    alternate.write_text(TYPES)
    meta = codec / "package.json"
    original = meta.read_text()
    redirect = original.replace("./types/sourcemap-codec.d.cts", "./types/alternate.d.cts")
    assert original != redirect
    with patch.dict(
        os.environ,
        SYNAPSE_DATA_DIR=str(base / "data"),
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_SHARED_WATCH="1",
        SYNAPSE_WATCH_EVENTS="1",
    ):
        try:
            async with session(python, root, root, False):
                pass
            helper.write_text('process.stdout.write("synapse-typescript/2");')
            async with session(python, root, root, False):
                pass
            shutil.copyfile("backends/typescript/calls.cjs", helper)
            for grant in (None, other):
                async with session(python, root, grant, False):
                    pass
            package.unlink()
            async with session(python, root, root, False):
                pass
            package.write_text('{"type":"commonjs"}')
            nested = codec / MANIFEST
            nested.write_text("{}")
            async with session(python, root, root, False):
                pass
            nested.unlink()
            link = root / "node_modules/linked"
            link.symlink_to(tools, target_is_directory=True)
            async with session(python, root, root, False):
                pass
            link.unlink()
            print(
                "structural fallback for missing tools, trust or boundary, nested config and link"
            )
            async with (
                session(python, root, None, False) as plain,
                session(python, root, root, True) as active,
            ):
                ids = orient_handles(await call(plain, None, terms=["entry", "total"]))
                keys = [ids["entry", CLIENT, 2], ids["total", CLIENT, 3]]
                generations = set()

                async def check(label: str, expected: str) -> str:
                    generation = await route(active, keys, [2], "TypeScript")
                    assert generation not in generations
                    generations.add(generation)
                    assert any(name.endswith(expected) for name in compiler(root, tsc))
                    print(label, len(generations), expected)
                    return generation

                async def gap() -> None:
                    for _ in range(12):
                        await unavailable(active, keys)
                        await asyncio.sleep(0.1)
                    page = json.loads(await call(plain, None, symbols=keys, mode="path"))
                    assert (
                        page["status"] == "found"
                        and page["coverage"]["scope"] == "indexed-exact-scoped-calls"
                    )

                first = await check("initial", "sourcemap-codec.d.cts")
                alternate.write_bytes(b"\xff")
                assert await route(active, keys, [2], "TypeScript") == first
                save(meta, redirect)
                await gap()
                save(alternate, TYPES)
                await check("selected invalid bytes repaired", "alternate.d.cts")
                save(alternate, BAD)
                await unavailable(active, keys)
                compiler(root, tsc, error="TS2345")
                await gap()
                save(alternate, TYPES)
                await check("type error repaired", "alternate.d.cts")
                save(meta, original)
                await unavailable(active, keys)
                await check("redirect restored", "sourcemap-codec.d.cts")
                save(package, '{"type":"module"}')
                await unavailable(active, keys)
                await check("module boundary", "sourcemap-codec.d.mts")
                nested.write_text("{}")
                await gap()
                nested.unlink()
                await check("nested project removed", "sourcemap-codec.d.mts")

            bundler(other)
            for layout in ("small", "large"):
                if layout == "large":
                    (other / "package.json").write_text("{}")
                    shutil.copytree(modules, other / "node_modules")
                listed = subprocess.check_output(
                    ["node", tsc, "-p", ".", "--noEmit", "--listFiles"],
                    cwd=other,
                    text=True,
                    timeout=30,
                )
                expected = ["app/report.ts", "math/sum.ts", "math/scale.ts"]
                assert {
                    line.removeprefix(str(other) + "/")
                    for line in listed.splitlines()
                    if line.startswith(str(other) + "/")
                } == set(expected)
                async with session(python, other, other, True) as active:
                    names = ["render", "sum", "twice"]
                    ids = orient_handles(await call(active, None, terms=names))
                    chain = [
                        ids[name, file, line]
                        for name, file, line in zip(names, expected, (2, 2, 1), strict=True)
                    ]
                    await route(active, chain, [2, 2], "TypeScript")
                    print("bundler", layout, names)
            helper.write_text(
                'if (process.argv[3] === "--discover-info") {'
                'process.stdout.write("synapse-typescript/discover/1 6.0.3");'
                '} else { require("node:fs").writeFileSync("waiting.pid", String(process.pid));'
                "setTimeout(() => {}, 60000); }"
            )
            marker = tools / "waiting.pid"
            async with asyncio.timeout(10):
                async with session(python, root, root, True):
                    while not marker.exists() or not marker.read_text():
                        await asyncio.sleep(0.03)
                    pid = int(marker.read_text())
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    print("blocked compiler stopped on stdio shutdown")
                else:
                    raise AssertionError("Discovery process survived the session")
        finally:
            for workspace in (root, other):
                if workspace.exists():
                    request_watch_stop(workspace)
                    assert wait_for_watch_to_stop(workspace)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp).resolve(), Path(sys.argv[1]).resolve()))
