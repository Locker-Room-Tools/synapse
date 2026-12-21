"""Run one nested C# project under a separately granted repository."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from mcp import ClientSession

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native29 import route
from research.navigation.native36 import PROJECT
from research.navigation.native47 import ASSETS, CS, fixture
from research.navigation.native51 import visible
from research.navigation.native63 import ENTRY
from research.navigation.native65 import structural, withheld
from research.navigation.native75 import PROGRAM, STATES, reference
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

APP = "app/App.csproj"
OTHER = "other/App.csproj"
FILE = "app/Program.cs"
PROPS = "Directory.Build.props"
PICK = "Pick(default(Key))"


async def handles(client: ClientSession, file: str) -> dict[int, str]:
    page = await call(client, None, terms=["Same", "Common", "Choose", "Pick"], path_scope=file)
    return {line: h for (_, path, line), h in orient_handles(page).items() if path == file}


async def verify(client: ClientSession, file: str, expected: int, marker: str) -> str:
    h = await handles(client, file)
    pair = [h[10], h[expected]]
    generation = await route(client, pair, [10])
    path = json.loads(await call(client, None, symbols=pair, mode="path", focus="source"))
    (hop,) = path["hops"]
    assert hop["file"] == file and hop["column"] == PROGRAM.splitlines()[9].index("Pick") + 1, hop
    assert path["coverage"]["generation"] == generation and marker in json.dumps(path["src"])
    other = 12 if expected == 11 else 11
    missing = await withheld(client, [h[10], h[other]], generation)
    assert not json.loads(missing)["coverage"]["limits_hit"]
    return generation


async def plain(client: ClientSession, file: str, marker: str) -> None:
    h = await handles(client, file)
    await visible(client, h[10], marker)
    await structural(client, [h[8], h[9]])


def captured_files(root: Path, python: Path, project: str = APP) -> set[str]:
    captured = json.loads(
        subprocess.check_output(
            [
                python,
                "-I",
                "-c",
                "from pathlib import Path; import json, sys; "
                "from synapse.core.watch.project import _inputs; "
                "print(json.dumps(sorted(_inputs(Path.cwd(), sys.argv[1]))))",
                project,
            ],
            cwd=root,
            text=True,
        )
    )
    return set(captured)


def describe(root: Path, helper: Path) -> dict[str, Any]:
    build = dict(project=APP, framework="net11.0", configuration="Debug")
    description: dict[str, Any] = json.loads(
        subprocess.check_output(
            ["dotnet", helper, "--describe"],
            input=json.dumps(dict(root=str(root), managed=True, build=build)),
            text=True,
        )
    )
    return description


def inventory(root: Path, python: Path, helper: Path) -> None:
    captured = captured_files(root, python)
    description = describe(root, helper)
    files = set(description["files"])
    assert {FILE, APP, PROPS, "app/" + ASSETS} <= files <= captured
    assert FILE in description["documents"] and not any(f.startswith("other/") for f in files)
    assert {OTHER, "other/Program.cs", "other/" + ASSETS} <= captured
    print(
        "inventory",
        len(captured),
        len(files),
        len(description["documents"]),
        "extra",
        sorted(captured - files),
    )


async def exercise(root: Path, old: Path, python: Path, helper: Path) -> None:
    tool = shutil.which("dotnet")
    assert tool
    dotnet = Path(tool)
    app, sibling, control = root / "app", root / "other", root.parent / "reference/app"
    assets = {}

    def setup(folder: Path) -> None:
        folder.parent.mkdir(parents=True, exist_ok=True)
        fixture(folder, dotnet, PROJECT)
        save(folder / CS, PROGRAM)
        assets[folder] = (folder / ASSETS).read_bytes()

    setup(app)
    setup(control)
    marker = PICK
    async with (
        session(old, root, root, False) as top,
        session(old, app, app, True) as child,
        session(python, root, root, True) as active,
    ):
        await plain(top, FILE, marker)
        expected = reference(control, dotnet)
        assert expected == 12
        child_gen = await verify(child, CS, expected, marker)
        generations = {await verify(active, FILE, expected, marker)}
        local = await handles(child, CS)
        for state, define in STATES:
            for folder in (control.parent, root):
                path = folder / PROPS
                if define:
                    save(
                        path,
                        "<Project><PropertyGroup><DefineConstants>$(DefineConstants);"
                        f"{define}</DefineConstants></PropertyGroup></Project>",
                    )
                else:
                    path.unlink()
            assert (app / CS).read_bytes() == (control / CS).read_bytes()
            expected = reference(control, dotnet)
            assert expected == (11 if define == "NARROW" else 12)
            await plain(top, FILE, marker)
            if define:
                await withheld(child, [local[10], local[11]])
                await withheld(child, [local[10], local[12]])
                await visible(child, local[10], marker)
                async with session(old, app, app, False) as fresh:
                    await plain(fresh, CS, marker)
            else:
                assert await verify(child, CS, expected, marker) != child_gen
            generations.add(await verify(active, FILE, expected, marker))
            marker = f"{PICK} /* {state} */"
            for folder in (app, control):
                save(folder / CS, PROGRAM.replace(PICK, marker))
            await visible(active, (await handles(active, FILE))[10], marker)
            generations.add(await verify(active, FILE, expected, marker))
            print(state, "compiled and verified", expected, "generations", len(generations))
        assert len(generations) == 9

        setup(sibling)
        save(root / PROPS, "<Project/>")
        await verify(active, FILE, 12, marker)
        inventory(root, python, helper)
        h = await handles(active, FILE)
        other = await handles(active, "other/Program.cs")
        assert set(h.values()).isdisjoint(other.values())
        generation = await verify(active, FILE, 12, marker)
        for pair, roles in [
            ([other[10], h[12]], ("start",)),
            ([h[10], other[11], h[12]], ("via",)),
            ([h[10], other[12]], ("end",)),
            ([other[10], other[12]], ("start", "end")),
        ]:
            await withheld(active, pair, generation, outside=roles)
        save(sibling / CS, PROGRAM.replace(PICK, PICK + " + 0"))
        await visible(active, other[10], PICK + " + 0")
        edited = await verify(active, FILE, 12, marker)
        assert edited != generation
        print("sibling source invalidated", generation, edited)
        restore = app / ASSETS
        restore.unlink()
        await withheld(active, [h[10], h[12]])
        await visible(active, h[10], marker)
        assert not restore.exists()
        restore.write_bytes(assets[app])
        assert await verify(active, FILE, 12, marker) != edited
        print("missing assets withdrawn, restored")
    assert all((folder / ASSETS).read_bytes() == before for folder, before in assets.items())
    await controls(root, old, python, marker)


async def controls(root: Path, old: Path, python: Path, marker: str) -> None:
    async with session(old, root, root, False) as stock:
        first = await handles(stock, FILE)
        second = await handles(stock, "other/Program.cs")
        for a in (first, second):
            for b in (first, second):
                await structural(stock, [a[8], b[9]], found=False)
        await visible(stock, first[10], marker)
        print("stock duplicate Same -> Common: two local and two cross-project misses")

    log = root.parent / "controls.jsonl"
    log.touch()
    with patch.dict(
        os.environ, REPLAY_ENTRIES=json.dumps([OTHER]), REPLAY_LOG=str(log), REPLAY_OBSERVE_ONLY="1"
    ):
        async with session(python, root, root, True, entry=ENTRY) as peer:
            gen = await verify(peer, "other/Program.cs", 12, PICK + " + 0")
            await withheld(peer, [first[10], first[12]], gen, outside=("start", "end"))
    commands = {json.loads(row)[-1] for row in log.read_text().splitlines()}
    assert {"--info", "--describe", "--calls"} <= commands, commands
    print("sibling selected independently, first project excluded")

    (root / "link").symlink_to(root / "app", target_is_directory=True)
    (root / "Alias.csproj").symlink_to(root / APP)
    for label, entries, grant in [
        ("none", [], root),
        ("ambiguous", [APP, OTHER], root),
        ("missing", ["missing/App.csproj"], root),
        ("linked file", ["Alias.csproj"], root),
        ("linked directory", ["link/App.csproj"], root),
        ("escape", ["../reference/app/App.csproj"], root),
        ("absolute", [str(root.parent / "reference/app/App.csproj")], root),
        ("wrong grant", [APP], root / "app"),
    ]:
        log.write_text("")
        with patch.dict(
            os.environ,
            REPLAY_ENTRIES=json.dumps(entries),
            REPLAY_LOG=str(log),
            REPLAY_OBSERVE_ONLY="1",
        ):
            async with session(python, root, grant, False, entry=ENTRY) as client:
                await visible(client, first[10], marker)
                await structural(client, [first[8], first[9]], found=False)
        assert all(json.loads(row)[0] == "temp" for row in log.read_text().splitlines())
        print(label, "structural without helper")


async def run(base: Path, old: Path, candidate: Path) -> None:
    data = base / "data"
    root = base / "repo"
    helper = data / "roslyn"
    shutil.copytree(old / "csharp/out/bin/RoslynProject/release", helper)
    os.environ.update(SYNAPSE_DATA_DIR=str(data), REPLAY_ENTRIES=json.dumps([APP]))
    try:
        await exercise(root, old / "venv/bin/python", candidate, helper / "RoslynProject.dll")
    finally:
        for folder in (root, root / "app"):
            request_watch_stop(folder)
            assert wait_for_watch_to_stop(folder)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(
            run(Path(tmp).resolve(), Path(sys.argv[1]).resolve(), Path(sys.argv[2]).absolute())
        )
