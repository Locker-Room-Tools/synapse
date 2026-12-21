"""Exercise trusted TypeScript projects over stdio with a separately installed wheel."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from research.navigation.native18 import elapsed
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import group_exists, save
from research.navigation.native26 import session
from research.navigation.native27 import route, unavailable
from research.navigation.native30 import ALT, BARREL, BASE, BLUE, CLIENT, GREEN, fixture
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_root, db_file_path


def codec(root: Path, package: Path, compiler: Path, node: Path) -> None:
    assert json.loads((package / "package.json").read_text())["version"] == "1.6.0"
    shutil.copytree(package / "src", root / "src")
    (root / "tsconfig.json").write_text(
        '{"compilerOptions":{"strict":true,"module":"Preserve","types":[]}}'
    )
    (root / "host.d.ts").write_text(
        "declare const Buffer: { from(data: ArrayBufferLike, offset: number, "
        "length: number): { toString(): string } };"
    )
    subprocess.run([node, compiler / "lib/tsc.js", "-p", root, "--noEmit"], check=True)


@asynccontextmanager
async def stalled_node(
    python: Path, root: Path, node: Path, pair: list[str], dependency: Path, replacement: str
) -> AsyncIterator[None]:
    """Pass the startup probe, then verify cancellation on edit and EOF."""
    base = root.parent
    marker = base / "pid"
    shim = base / "node"
    shim.write_text("""#!/bin/sh
if [ "$3" = "--info" ] || [ "$2" = "--version" ]; then exec "$HOST" "$@"; fi
echo "$$" > "$MARKER"
exec /bin/sleep 120
""")
    shim.chmod(0o700)

    async def worker(previous: int = 0) -> int:
        async with asyncio.timeout(10):
            while True:
                if (
                    marker.exists()
                    and (value := marker.read_text().strip())
                    and int(value) != previous
                ):
                    assert group_exists(int(value))
                    return int(value)
                await asyncio.sleep(0.03)

    with patch.dict(
        os.environ,
        PATH=str(base) + os.pathsep + os.environ["PATH"],
        MARKER=str(marker),
        HOST=str(node),
    ):
        async with session(python, root, root, True) as blocked:
            first = await worker()
            await unavailable(blocked, pair)
            save(dependency, replacement)
            second = await worker(first)
            assert not group_exists(first)
            yield
        assert not group_exists(second)


async def exercise(
    python: Path, node: Path, modules: Path, base: Path, *, membership: bool = False
) -> None:
    root, real = base / "fixture", base / "codec"
    fixture(root)
    compiler = modules / "typescript"
    codec(real, modules / "@jridgewell/sourcemap-codec", compiler, node)
    helper = data_root() / "typescript/calls.cjs"
    package = root / "package.json"
    config = root / "base.json"
    barrel = root / BARREL
    try:
        async with session(python, root, root, False):
            pass
        shutil.copytree(compiler, helper.parent / "node_modules/typescript")
        shutil.copy(Path(__file__).resolve().parents[2] / "backends/typescript/calls.cjs", helper)
        async with session(python, root, base, False):
            pass
        (base / "external.json").write_text(BASE)
        manifest = root / "tsconfig.json"
        original_config = manifest.read_text()
        for unsupported in (
            '{"extends":"../external.json"}',
            '{"compilerOptions":{"types":["node"]}}',
            '{"include":["../**/*.ts"]}',
            '{"compilerOptions":{"allowJs":true}}',
        ):
            save(manifest, unsupported)
            async with session(python, root, root, False):
                pass
        save(manifest, original_config)
        source = root / CLIENT
        caller = source.read_bytes()
        (base / "outside.ts").write_text("declare const outside: number;")
        for directive in ('path="../../outside.ts"', 'types="node"'):
            source.write_text(f"/// <reference {directive} />\n" + caller.decode("utf-8-sig"))
            async with session(python, root, root, False):
                pass
        source.write_bytes(caller)
        print(
            "missing helper, parent trust, external config, ambient types, "
            "outside include, triple-slash references and JS structural"
        )
        assert not db_file_path(real).exists()
        async with session(python, real, real, True) as cold:
            terms = ["encodeOriginalScopes", "_encodeOriginalScopes", "encodeInteger"]
            data = orient_handles(await call(cold, None, terms=terms))
            keys = [
                data[terms[0], "src/scopes.ts", 88],
                data[terms[1], "src/scopes.ts", 98],
                data[terms[2], "src/vlq.ts", 35],
            ]
            await route(cold, keys, [92, 111], "TypeScript")
            print("cold codec encodeOriginalScopes -> _encodeOriginalScopes -> encodeInteger")

        async with session(python, root, None, False) as plain:
            terms = ["entry", "bridge", "work", "controls", "unused", "ping"]
            page = await call(plain, None, terms=terms)
            handles = orient_handles(page)
            entry, bridge = handles["entry", CLIENT, 2], handles["bridge", CLIENT, 3]
            blue, green = (handles["work", f"src/{name}.ts", 3] for name in ("blue", "green"))
            pair = [entry, blue]
            baseline = await call(plain, None, symbols=pair, mode="path")
            assert json.loads(baseline)["coverage"]["scope"] == "indexed-exact-scoped-calls"
            generations = set()
            async with session(python, root, root, True) as active:
                assert (await plain.list_tools()).tools == (await active.list_tools()).tools
                assert await call(active, None, terms=terms) == page

                async def check(target: str) -> None:
                    generation = await route(active, [entry, bridge, target], [2, 3], "TypeScript")
                    assert generation not in generations
                    generations.add(generation)
                    negatives = [[entry, green if target == blue else blue]]
                    for name, line in (("ping", 5), ("ping", 6), ("unused", 7)):
                        negatives.append(
                            [handles["controls", CLIENT, 8], handles[name, CLIENT, line]]
                        )
                    for i, keys in enumerate(negatives):
                        reply = json.loads(await call(active, None, symbols=keys, mode="path"))
                        assert reply["coverage"]["generation"] == generation, reply
                        if membership and i == 0:
                            assert reply["status"] == "outside-build", reply
                            assert reply["coverage"]["outside_build"] == ["end"], reply
                        else:
                            assert reply["status"] == "not-found", reply

                await check(blue)
                start = monotonic()
                source.write_bytes(caller.replace(b'"ok"', b'"edited"'))
                await unavailable(active, pair)
                async with asyncio.timeout(10):
                    while True:
                        wire = json.loads(
                            await call(active, None, symbols=[bridge], focus="source")
                        )
                        if wire["symbols"] and 'launch("edited")' in wire["symbols"][0].get(
                            "src", {}
                        ).get("text", ""):
                            break
                        await asyncio.sleep(0.02)
                visible = elapsed(start)
                await route(active, [entry, bridge, blue], [2, 3], "TypeScript")
                print("source and verified path ms", visible, elapsed(start))
                await check(blue)
                original = package.read_text()
                for path, text, target in (
                    (barrel, GREEN, green),
                    (config, ALT, blue),
                    (package, original.replace("other.js", "barrel.js"), green),
                    (package, original, blue),
                ):
                    save(path, text)
                    await unavailable(active, pair)
                    await check(target)
                print("barrel, inherited config and package redirects verified")
                save(config, "{")
                for _ in range(12):
                    await unavailable(active, pair)
                    await asyncio.sleep(0.1)
                save(config, BASE)
                await check(green)
                extra = root / "new.tsx"
                extra.touch()
                await unavailable(active, pair)
                extra.unlink()
                await check(green)
                save(barrel, BLUE)
                await check(blue)
                preferred = json.loads(BASE)
                preferred["compilerOptions"]["moduleSuffixes"] = [".preferred", ""]
                save(config, json.dumps(preferred))
                await check(blue)
                candidate = root / "src/barrel.preferred.ts"
                save(candidate, GREEN)
                await unavailable(active, pair)
                await check(green)
                candidate.unlink()
                await unavailable(active, pair)
                await check(blue)
                print("candidate addition and removal verified")
                print(
                    "failed load and unsupported input withdrawn and recovered",
                    len(generations),
                    "generations",
                )
            async with stalled_node(python, root, node, pair, barrel, GREEN):
                assert await call(plain, None, symbols=pair, mode="path") == baseline
            async with session(python, root, root, True) as fresh:
                assert (
                    await route(fresh, [entry, bridge, green], [2, 3], "TypeScript")
                    not in generations
                )
            assert await call(plain, None, symbols=pair, mode="path") == baseline
            print("edit and EOF cancelled workers, peer and restart verified")
    finally:
        for folder in (root, real):
            request_watch_stop(folder)
            assert wait_for_watch_to_stop(folder)


async def run() -> None:
    args = sys.argv[1:]
    membership = args[-1:] == ["--membership"]
    if membership:
        args.pop()
    python, node, modules = [Path(arg).absolute() for arg in args]
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WATCH_EVENTS="1",
        ):
            async with asyncio.timeout(180):
                await exercise(python, node, modules, base, membership=membership)


if __name__ == "__main__":
    asyncio.run(run())
