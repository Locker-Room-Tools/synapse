"""Compare live and cold C# paths with execution after a conditional file appears."""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp import ClientSession

from research.navigation import native77
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native29 import restore, route
from research.navigation.native36 import PROJECT
from research.navigation.native51 import visible
from research.navigation.native65 import withheld
from research.navigation.native74 import ENTRY
from research.navigation.native76 import APP, FILE, PROPS, captured_files
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

FLAG = "Choice.flag"
OFF = native77.ON.replace("true", "false")
CONDITION = native77.OPTION.replace("== 'true'", "== 'true' Or Exists('Choice.flag')")


def setup(root: Path, dotnet: Path, nested: bool) -> None:
    if nested:
        native77.fixture(root, dotnet)
        (root / native77.CHOICE).write_text(CONDITION)
    else:
        root.mkdir()
        (root / "other").mkdir()
        items = (
            '<ItemGroup><Compile Remove="Extra.cs" /></ItemGroup>'
            '<Import Project="Choice.targets" />'
        )
        (root / "App.csproj").write_text(PROJECT.replace("</Project>", items + "</Project>"))
        (root / "Program.cs").write_text(native77.ENTRY)
        (root / "Base.cs").write_text(native77.WIDE)
        (root / "Extra.cs").write_text(native77.NARROW)
        (root / "Choice.targets").write_text(CONDITION)
        restore(root, dotnet)
    (root / PROPS).write_text(OFF)


async def exercise(root: Path, python: Path, dotnet: Path, nested: bool, guarded: bool) -> None:
    control = root.with_name("reference")
    for folder in (root, control):
        setup(folder, dotnet, nested)
    project = APP if nested else "App.csproj"
    caller = FILE if nested else "Program.cs"
    base, extra = (native77.BASE, native77.EXTRA) if nested else ("Base.cs", "Extra.cs")
    flag = "lib/" + FLAG if nested else FLAG
    log = root.with_name("launches")
    hold = log.with_suffix(".hold")
    print("nested" if nested else "single", "guard", guarded)
    async with session(python, root, root, True, entry=ENTRY) as live:

        async def key(file: str, name: str) -> str:
            ids = orient_handles(await call(live, None, terms=[name], path_scope=file))
            return ids[name, file, 2]

        start = await key(caller, "Start")
        picks = {11: await key(extra, "Pick"), 22: await key(base, "Pick")}

        async def verify(client: ClientSession, value: int) -> str:
            pair = [start, picks[value]]
            gen = await route(client, pair, [2])
            page = json.loads(await call(client, None, symbols=pair, mode="path", focus="source"))
            (hop,) = page["hops"]
            assert (
                hop["file"] == caller
                and hop["column"] == native77.ENTRY.splitlines()[1].index("Pick") + 1
            )
            assert page["coverage"]["generation"] == gen and "Library.Pick(1)" in json.dumps(
                page["src"]
            )
            await visible(client, picks[value], f"=> {value};")
            await withheld(
                client, [start, picks[33 - value]], gen, outside=("end",) if value == 22 else ()
            )
            return gen

        def inputs() -> dict[str, bytes]:
            return {f: (root / f).read_bytes() for f in captured_files(root, python, project)}

        previous = await verify(live, 22)
        before = inputs()
        assert {project, caller, base, extra, PROPS} <= before.keys()
        for name, body, expected in [
            (flag, "", 11),
            (PROPS, native77.ON, 11),
            (PROPS, OFF, 11),
            (flag, None, 22),
            (PROPS, native77.ON, 11),
            (PROPS, OFF, 22),
            ("other/" + FLAG, "", 22),
            ("other/" + FLAG, None, 22),
        ]:
            log.write_text("")
            hold.touch()
            try:
                for folder in (control, root):
                    if body is None:
                        (folder / name).unlink()
                    else:
                        save(folder / name, body)
                value, sources = native77.reference(control, dotnet, nested=nested)
                assert value == expected
                assert sources == ({caller, base, extra} if value == 11 else {caller, base})
                changed = name == PROPS or guarded
                if changed:
                    async with asyncio.timeout(15):
                        while not log.read_text().endswith("\n"):
                            await asyncio.sleep(0.02)
                    main, command = json.loads(log.read_text())
                    assert not main and "RoslynProject.dll" in command
                    for target in picks.values():
                        await withheld(live, [start, target])
                else:
                    assert not log.read_bytes()
                await visible(live, start, "Library.Pick(1)")
            finally:
                hold.unlink()
            stale = name == flag and not guarded
            observed = 33 - value if stale else value
            current = await verify(live, observed)
            assert (previous != current) == changed
            after = inputs()
            delta = {f for f in before.keys() | after.keys() if before.get(f) != after.get(f)}
            assert delta == ({PROPS} if name == PROPS else set()), delta
            async with session(python, root, root, True) as fresh:
                await verify(fresh, value)
            assert await verify(live, observed) == current
            print(
                name,
                "remove" if body is None else "write",
                "compiled and cold",
                value,
                "live",
                observed,
                "inputs",
                sorted(delta),
                "generation",
                current,
            )
            previous, before = current, after


async def run(base: Path, old: Path, nested: bool, python: Path, guarded: bool) -> None:
    tool = shutil.which("dotnet")
    assert tool
    data = base / "data"
    root = base / "live"
    shutil.copytree(old / "csharp/out/bin/RoslynProject/release", data / "roslyn")
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data), REPLAY_LOG=str(base / "launches")):
        os.environ.pop("REPLAY_ENTRIES", None)
        if nested:
            os.environ["REPLAY_ENTRIES"] = json.dumps([APP])
        try:
            await exercise(root, python, Path(tool), nested, guarded)
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(
            run(
                Path(tmp).resolve(),
                Path(sys.argv[1]).resolve(),
                "--nested" in sys.argv,
                Path(sys.argv[2]).absolute(),
                "--guarded" in sys.argv,
            )
        )
