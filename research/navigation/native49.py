"""Exercise Pyright import evidence on the external re-exports from cycle 48."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp import ClientSession

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route, unavailable
from research.navigation.native32 import CLIENT, CONFIG
from research.navigation.native48 import LOCAL, SOURCE, TARGETS, export, host, paths, runtime
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

CALLER = (
    SOURCE
    + """
from bridge import via as launch
def indirect() -> int:
    return launch()
"""
)
BRIDGE = "from synapse48_local import blue as via\n"
EXTERNAL = "from synapse48_choice import pick as via\n"


async def replay(root: Path, python: Path, package: Path, cli: Path) -> None:
    root.mkdir()
    (root / CLIENT).write_text(CALLER)
    (root / LOCAL).write_text(TARGETS)
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    (root / CONFIG).write_text(json.dumps(dict(pythonVersion=version, typeCheckingMode="basic")))
    bridge = root / "bridge.py"
    bridge.write_text(BRIDGE)
    stub = package / "__init__.pyi"
    async with session(python, root, None, False) as plain:
        terms = ["choose", "common", "indirect", "shared", "blue", "green"]
        ids = orient_handles(await call(plain, None, terms=terms))
        common = [ids["common", CLIENT, 4], ids["shared", LOCAL, 1]]
        direct = ids["choose", CLIENT, 7]
        indirect = ids["indirect", CLIENT, 11]
        blue = ids["blue", LOCAL, 2]
        green = ids["green", LOCAL, 3]
        baseline = await call(plain, None, symbols=common, mode="path")

        async def verify(client: ClientSession, local: bool) -> str:
            generation = await route(client, common, [5], "Pyright")
            rejected = [[direct, blue], [direct, green], [indirect, green]]
            if local:
                assert await route(client, [indirect, blue], [12], "Pyright") == generation
            else:
                rejected.append([indirect, blue])
            for pair in rejected:
                page = json.loads(await call(client, None, symbols=pair, mode="path"))
                assert (
                    page["status"] == "not-found" and page["coverage"]["generation"] == generation
                ), page
                assert not page["coverage"]["limits_hit"]
            print("verified", generation, "local alias", local, "exclusions", len(rejected))
            return generation

        runtime(root, python, package, "blue")
        paths(root, cli, python, package)
        async with session(python, root, root, True) as active:
            generations = {await verify(active, True)}
            local_stub = bridge.with_suffix(".pyi")
            for color in ("blue", "green"):
                save(local_stub, BRIDGE.replace("blue", color) + '__all__ = ["via"]\n')
                await unavailable(active, common)
                script = (
                    "import sys; sys.path.insert(0, '.'); import client; print(client.indirect())"
                )
                output = subprocess.check_output(
                    [python, "-I", "-B", "-c", script], cwd=root, text=True
                )
                assert output.strip() == "11"
                generations.add(await verify(active, False))
                print("local stub", color, "CPython", output.strip())
            local_stub.unlink()
            await unavailable(active, common)
            generations.add(await verify(active, True))
            save(bridge, EXTERNAL)
            await unavailable(active, common)
            external = await verify(active, False)
            generations.add(external)
            for color in ("blue", "green"):
                stub.write_text(export(color))
                runtime(root, python, package, "blue")
                paths(root, cli, python, package, stub.name)
                async with session(python, root, root, True) as fresh:
                    await verify(fresh, False)
                assert await verify(active, False) == external
                print("stub", color)
            stub.unlink()
            save(package / "__init__.py", export("green"))
            runtime(root, python, package, "green")
            paths(root, cli, python, package)
            async with session(python, root, root, True) as replaced:
                await verify(replaced, False)
            assert await verify(active, False) == external
            hidden = package.rename(package.with_name("hidden"))
            runtime(root, python, package, None)
            paths(root, cli, python, package, None)
            async with session(python, root, root, True) as missing:
                for _ in range(24):
                    await unavailable(missing, common)
                    await unavailable(missing, [direct, green])
                    await asyncio.sleep(0.1)
            assert await verify(active, False) == external
            hidden.rename(package)
            save(bridge, BRIDGE)
            await unavailable(active, common)
            generations.add(await verify(active, True))
            assert len(generations) == 6
            assert (root / CLIENT).read_text() == CALLER
            assert await call(plain, None, symbols=common, mode="path") == baseline
            print("replacement, removal, local recovery and structural peer verified")


async def run(cache: Path, base: Path) -> None:
    (wheel,) = (cache / "cycle49/dist").glob("*.whl")
    python, package = host(base / "blue", wheel, "blue")
    tools = shutil.copytree(cache / "cycle32/tools/node_modules/pyright", base / "data/pyright")
    root = base / "project"
    with patch.dict(
        os.environ,
        SYNAPSE_DATA_DIR=str(base / "data"),
        SYNAPSE_SHARED_WATCH="1",
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_WATCH_EVENTS="1",
    ):
        try:
            await replay(root, python, package, tools / "index.js")
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
