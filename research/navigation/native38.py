"""Replay a small installed dependency tree against tsc and a trusted stdio server."""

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
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.project import _inputs
from synapse.core.watch.supervisor import request_watch_stop

PACKAGE = "@jridgewell/sourcemap-codec"
MANIFEST = "tsconfig.json"
CLIENT = "src/client.ts"
CONFIG = '{"compilerOptions":{"module":"NodeNext","strict":true,"types":[]}}'
CLEAN = """
export function entry(value: string) { return total([]); }
function total(lines: unknown[]) { return lines.length; }
"""
IMPORT = """import { decode } from "@jridgewell/sourcemap-codec";
export function entry(value: string) { return total(decode(value)); }
function total(lines: unknown[]) { return lines.length; }
"""
TYPES = "export declare function decode(value: string): unknown[];\n"
BAD = TYPES.replace("unknown[]", "number")


def compiler(root: Path, tsc: Path, *, error: str = "") -> set[str]:
    result = subprocess.run(
        [
            "node",
            tsc,
            "-p",
            ".",
            "--noEmit",
            "--pretty",
            "false",
            "--listFiles",
            "--traceResolution",
        ],
        cwd=root,
        text=True,
        capture_output=True,
        timeout=30,
    )
    output = result.stdout.replace(root.as_posix() + "/", "")
    if error:
        assert result.returncode and error in output, output[-500:]
    else:
        assert not result.returncode, output[-500:]
    selected = {
        line
        for line in output.splitlines()
        if line.startswith(("src/", "node_modules/")) and line.endswith((".ts", ".mts", ".cts"))
    }
    assert CLIENT in selected
    if f"node_modules/{PACKAGE}/types/sourcemap-codec.d.cts" in selected:
        assert "src/node_modules" in output and f"{PACKAGE}/package.json" in output
        assert "/types/scopes.cts' does not exist" in output
    return selected


async def exercise(root: Path, python: Path, modules: Path) -> None:
    root.mkdir()
    tsc = modules / "typescript/lib/tsc.js"
    config = root / MANIFEST
    config.write_text(CONFIG)
    package = root / "package.json"
    package.write_text('{"type":"commonjs"}')
    client = root / CLIENT
    client.parent.mkdir()
    client.write_text(CLEAN)
    deps = root / "node_modules"
    codec = deps / PACKAGE
    names = ["entry", "total"]

    async def layout(label: str, files: set[str]) -> None:
        assert compiler(root, tsc) == files
        sources = _inputs(root, MANIFEST)
        async with session(python, root, root, True) as active:
            ids = orient_handles(await call(active, None, terms=names))
            handles = [ids[name, CLIENT, i] for i, name in enumerate(names, 2)]
            await route(active, handles, [2], "TypeScript")
        print(label, len(sources), sum(map(len, sources.values())), sorted(files))

    await layout("clean", {CLIENT})
    assert json.loads((modules / PACKAGE / "package.json").read_text())["version"] == "1.6.0"
    shutil.copytree(modules / PACKAGE, codec)
    await layout("unused", {CLIENT})
    save(client, IMPORT)
    cjs = {CLIENT} | {
        f"node_modules/{PACKAGE}/types/{name}.d.cts"
        for name in ("sourcemap-codec", "scopes", "range-mappings")
    }
    await layout("import", cjs)
    ambient = deps / "@types/probe/index.d.ts"
    ambient.parent.mkdir(parents=True)
    ambient.write_text("declare const marker: 1;")
    assert compiler(root, tsc) == cjs
    save(config, CONFIG.replace("[]", '["probe"]'))
    assert compiler(root, tsc) == cjs | {"node_modules/@types/probe/index.d.ts"}
    async with session(python, root, root, False):
        pass
    save(config, CONFIG)
    package.unlink()
    async with session(python, root, root, False):
        pass
    package.write_text('{"type":"commonjs"}')
    outside = root.parent / "external"
    outside.mkdir()
    link = deps / "linked"
    link.symlink_to(outside, target_is_directory=True)
    async with session(python, root, root, False):
        pass
    link.unlink()
    meta = codec / "package.json"
    original = meta.read_text()
    alternate = codec / "types/alternate.d.cts"
    alternate.write_text(TYPES)
    redirect = original.replace("./types/sourcemap-codec.d.cts", "./types/alternate.d.cts")
    assert redirect != original
    async with (
        session(python, root, None, False) as plain,
        session(python, root, root, True) as active,
    ):
        ids = orient_handles(await call(plain, None, terms=names))
        pair = [ids[name, CLIENT, i] for i, name in enumerate(names, 2)]
        generations = set()

        async def check(label: str, files: set[str]) -> None:
            current = await route(active, pair, [2], "TypeScript")
            assert current not in generations
            generations.add(current)
            assert compiler(root, tsc) == files, label
            print(label, len(generations), sorted(files))

        async def withheld(label: str) -> None:
            for _ in range(12):
                await unavailable(active, pair)
                await asyncio.sleep(0.1)
            page = json.loads(await call(plain, None, symbols=pair, mode="path"))
            assert (
                page["status"] == "found"
                and page["coverage"]["scope"] == "indexed-exact-scoped-calls"
            ), page
            print(label, "withdrawn, structural path available")

        await check("initial", cjs)
        save(package, '{"type":"module"}')
        await unavailable(active, pair)
        await check("ESM", {file.replace(".d.cts", ".d.mts") for file in cjs})
        save(package, '{"type":"commonjs"}')
        await check("CJS", cjs)
        alt = {CLIENT, alternate.relative_to(root).as_posix()}
        save(meta, redirect)
        await unavailable(active, pair)
        await check("exports", alt)
        save(alternate, BAD)
        await withheld("changed declaration")
        assert compiler(root, tsc, error="TS2345") == alt
        save(alternate, TYPES)
        await check("repaired", alt)
        nearer = root / "src/node_modules" / PACKAGE
        nearer.mkdir(parents=True)
        (nearer / "package.json").write_text('{"types":"./index.d.ts"}')
        index = nearer / "index.d.ts"
        index.write_text(BAD)
        await withheld("nearer package")
        near = {CLIENT, index.relative_to(root).as_posix()}
        assert compiler(root, tsc, error="TS2345") == near
        save(index, TYPES)
        await check("nearer repaired", near)
        shutil.rmtree(root / "src/node_modules")
        await check("nearer removed", alt)
        stash = root.parent / "stash"
        codec.rename(stash)
        await withheld("missing dependency")
        assert compiler(root, tsc, error="TS2307") == {CLIENT}
        async with session(python, root, root, False):
            pass
        stash.rename(codec)
        await check("restored", alt)
        link.symlink_to(outside, target_is_directory=True)
        await withheld("outside link")
        link.unlink()
        await check("link removed", alt)
        save(meta, original)
        await check("original export", cjs)
        transitive = codec / "types/scopes.d.cts"
        data = transitive.read_bytes()
        transitive.unlink()
        await withheld("missing transitive declaration")
        assert compiler(root, tsc, error="TS2307") == cjs - {
            transitive.relative_to(root).as_posix()
        }
        transitive.write_bytes(data)
        await check("transitive restored", cjs)
        assert client.read_text() == IMPORT
    for target in ("./src/sourcemap-codec.ts", "./dist/sourcemap-codec.umd.js"):
        save(meta, original.replace("./types/sourcemap-codec.d.cts", target))
        async with session(python, root, root, False):
            print("structural", target)


async def run(base: Path, cache: Path) -> None:
    modules = cache / "cycle31/tools/node_modules"
    tools = base / "data/typescript"
    shutil.copytree(modules / "typescript", tools / "node_modules/typescript")
    shutil.copy(Path("backends/typescript/calls.cjs"), tools)
    root = base / "live"
    with patch.dict(
        os.environ,
        SYNAPSE_DATA_DIR=str(base / "data"),
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_SHARED_WATCH="1",
        SYNAPSE_WATCH_EVENTS="1",
    ):
        try:
            await exercise(root, cache / "cycle38/venv/bin/python", modules)
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp).resolve(), Path(sys.argv[1]).resolve()))
