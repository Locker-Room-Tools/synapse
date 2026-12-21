"""Compare inherited MSBuild settings against a separately compiled C# project."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import unavailable
from research.navigation.native29 import route
from research.navigation.native36 import PROJECT
from research.navigation.native47 import ASSETS, CS, SOURCE, fixture
from research.navigation.native51 import visible
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

PROGRAM = SOURCE.replace("NET9_0", "NARROW")
STATES = [("create", "NARROW"), ("replace", "WIDE"), ("reset", "NARROW"), ("remove", "")]


def reference(root: Path, dotnet: Path) -> int:
    subprocess.run([dotnet, "build", "--no-restore", "-t:Rebuild", "-v:q"], cwd=root, check=True)
    output = subprocess.check_output([dotnet, root / "bin/Debug/net11.0/App.dll"], text=True)
    return {"1 11 40": 11, "1 22 40": 12}[output.strip()]


async def exercise(
    base: Path, python: Path, dotnet: Path, filename: str, parent: bool, guarded: bool
) -> None:
    root, control = base / "live/app", base / "reference/app"
    assets = {}
    for folder in (root, control):
        folder.parent.mkdir(parents=True)
        fixture(folder, dotnet, PROJECT)
        save(folder / CS, PROGRAM)
        assets[folder] = (folder / ASSETS).read_bytes()
    print(filename, "parent" if parent else "local", "guard", guarded)
    async with session(python, root, root, True) as active:
        keys = orient_handles(await call(active, None, terms=["Choose", "Pick", "Same", "Common"]))
        h = {line: handle for (_, file, line), handle in keys.items() if file == CS}
        pairs = {line: [h[10], h[line]] for line in (11, 12)}

        async def verify(client: ClientSession, line: int) -> str:
            gen = await route(client, pairs[line], [10])
            other = json.loads(await call(client, None, symbols=pairs[23 - line], mode="path"))
            assert other["status"] == "not-found" and not other["coverage"]["limits_hit"], other
            assert other["coverage"]["generation"] == gen
            return gen

        previous = reference(control, dotnet)
        assert previous == 12
        generation = await verify(active, previous)
        for state, define in STATES:
            for folder in (control, root):
                path = (folder.parent if parent else folder) / filename
                if define:
                    save(
                        path,
                        "<Project><PropertyGroup><DefineConstants>$(DefineConstants);"
                        + define
                        + "</DefineConstants></PropertyGroup></Project>",
                    )
                else:
                    path.unlink()
            assert (root / CS).read_bytes() == (control / CS).read_bytes()
            expected = reference(control, dotnet)
            assert expected == (11 if define == "NARROW" else 12)
            blocked = guarded and parent and bool(define)
            if blocked:
                for pair in pairs.values():
                    await unavailable(active, pair)
            else:
                stale = parent and not guarded
                current = await verify(active, previous if stale else expected)
                assert (current == generation) == stale
                generation = current
            await visible(active, h[10], "Pick(default(Key))")
            async with session(python, root, root, not blocked) as fresh:
                if blocked:
                    page = json.loads(await call(fresh, None, symbols=[h[8], h[9]], mode="path"))
                    assert page["status"] == "found"
                    assert page["coverage"]["scope"] == "indexed-exact-scoped-calls"
                else:
                    await verify(fresh, expected)
                await visible(fresh, h[10], "Pick(default(Key))")
            marker = f"Pick(default(Key)) /* {state} */"
            for folder in (control, root):
                save(folder / CS, PROGRAM.replace("Pick(default(Key))", marker))
            await visible(active, h[10], marker)
            if blocked:
                for pair in pairs.values():
                    await unavailable(active, pair)
            else:
                edited = await verify(active, expected)
                assert edited != generation
                generation = edited
            assert all(
                (folder / ASSETS).read_bytes() == before for folder, before in assets.items()
            )
            print(
                state,
                "compiled",
                expected,
                "active",
                "withheld" if blocked else previous if parent and not guarded else expected,
                "fresh",
                "structural" if blocked else expected,
                "after edit",
                "withheld" if blocked else expected,
            )
            previous = expected


async def run(build: Path, base: Path, guarded: bool) -> None:
    dotnet = shutil.which("dotnet")
    assert dotnet
    data = base / "data"
    os.environ.update(
        SYNAPSE_DATA_DIR=str(data),
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_SHARED_WATCH="1",
        SYNAPSE_WATCH_EVENTS="1",
    )
    shutil.copytree(build / "csharp/out/bin/RoslynProject/release", data / "roslyn")
    for name in ("Directory.Build.props", "Directory.Build.targets"):
        for parent in (True, False):
            case = base / f"{name}-{parent}"
            root = case / "live/app"
            try:
                await exercise(case, build / "venv/bin/python", Path(dotnet), name, parent, guarded)
            finally:
                request_watch_stop(root)
                assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve(), "--guarded" in sys.argv))
