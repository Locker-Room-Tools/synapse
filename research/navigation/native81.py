"""Replay overlapping saves on a prepared single-target Serilog library."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native29 import serilog
from research.navigation.native47 import analyze
from research.navigation.native51 import visible
from research.navigation.native79 import HOST, counts
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

PROJECT = "Serilog.csproj"
FILE = "Events/LogEventProperty.cs"
SETTINGS = "Settings/KeyValuePairs/"
PREFIX = "Serilog.Settings.KeyValuePairs."
ORIGINAL = "IsValidName(name)"
SWITCH = PREFIX + "KeyValuePairSettings.IsValidSwitchName(name)"
ACCESSOR = PREFIX + "SettingValueConversions.TryParseStaticMemberAccessor(name, out _, out _)"
TARGETS = {
    ORIGINAL: ("IsValidName", FILE, 67),
    SWITCH: ("IsValidSwitchName", SETTINGS + "KeyValuePairSettings.cs", 159),
    ACCESSOR: ("TryParseStaticMemberAccessor", SETTINGS + "SettingValueConversions.cs", 137),
}


def build(dotnet: Path, root: Path, target: str) -> None:
    subprocess.run(
        [dotnet, "build", PROJECT, "--no-restore", "-v:q", "-t:" + target],
        cwd=root,
        check=True,
        timeout=90,
    )


def reference(root: Path, dotnet: Path, helper: Path) -> dict[str, int]:
    source = (root / FILE).read_text()
    assert source.count(ORIGINAL) == 1
    columns = {}
    for expression, (name, file, line) in TARGETS.items():
        body = source.replace(ORIGINAL, expression)
        save(root / FILE, body)
        build(dotnet, root, "Build")
        _, facts = analyze(root, dotnet, helper, PROJECT, "net9.0")
        lines = body.encode().splitlines(keepends=True)
        column = lines[74].index(name.encode()) + 1
        offset = sum(map(len, lines[:74])) + column - 1
        (fact,) = facts[FILE, offset]
        (target,) = fact.targets
        print("reference", name, column, target)
        assert fact.role == "call" and target.file == file
        data = (root / file).read_bytes()
        assert data[: target.start].count(b"\n") + 1 == line
        columns[expression] = column
    return columns


async def exercise(
    base: Path, python: Path, dotnet: Path, checkout: Path, helper: Path, columns: dict[str, int]
) -> None:
    root, data, log = base / "live", base / "data", base / "events"
    shutil.copytree(helper, data / "roslyn")
    os.environ.update(SYNAPSE_DATA_DIR=str(data), REPLAY_LOG=str(log))
    serilog(root, dotnet, checkout)
    build(dotnet, root, "Build")
    assets = root / "obj/project.assets.json"
    initial = assets.read_bytes()
    source = (root / FILE).read_text()
    try:
        async with session(python, root, root, True, entry=HOST) as client:
            names = ["EnsureValidName", *(value[0] for value in TARGETS.values())]
            ids = orient_handles(await call(client, None, terms=names))
            caller = ids["EnsureValidName", FILE, 71]
            handles = {key: ids[value] for key, value in TARGETS.items()}

            async def sample(expected: str) -> str | None:
                generation = None
                for expr, handle in handles.items():
                    pair = [caller, handle]
                    page = json.loads(
                        await call(client, None, symbols=pair, mode="path", focus="source")
                    )
                    coverage = page["coverage"]
                    assert coverage["scope"] == "verified-backend-calls"
                    if page["status"] in ("unavailable", "stale"):
                        assert "generation" not in coverage and not {
                            "src",
                            "nodes",
                            "hops",
                        }.intersection(page)
                    elif expr != expected:
                        assert page["status"] == "not-found", page
                    else:
                        assert (
                            page["status"] == "found" and [n["h"] for n in page["nodes"]] == pair
                        ), page
                        (hop,) = page["hops"]
                        assert (hop["res"], hop["file"], hop["line"], hop["column"]) == (
                            "backend",
                            FILE,
                            75,
                            columns[expr],
                        ), page
                        assert expr in json.dumps(page["src"]), page
                        generation = str(coverage["generation"])
                return generation

            async def recover(expected: str) -> str:
                async with asyncio.timeout(90):
                    while not (fresh := await sample(expected)):
                        await asyncio.sleep(0.05)
                    return fresh

            async def edit(expr: str) -> float:
                save(root / FILE, source.replace(ORIGINAL, expr))
                start = monotonic()
                assert await sample(expr) is None
                await visible(client, caller, expr)
                print("source", TARGETS[expr][0], round(1000 * (monotonic() - start)))
                assert await sample(expr) is None
                return start

            generation = await recover(ORIGINAL)
            seen = {generation}
            await asyncio.sleep(0.45)
            for phase in ("Build", "Rebuild", "isolated", "overlap"):
                offset = len(log.read_text().splitlines())
                expected = ORIGINAL
                if phase in ("Build", "Rebuild"):
                    task = asyncio.create_task(asyncio.to_thread(build, dotnet, root, phase))
                    while not task.done():
                        await visible(client, caller, ORIGINAL)
                        await sample(ORIGINAL)
                        await asyncio.sleep(0.05)
                    await task
                    start = monotonic()
                elif phase == "isolated":
                    expected = SWITCH
                    start = await edit(expected)
                else:
                    first = await edit(ACCESSOR)
                    async with asyncio.timeout(10):
                        while not any(
                            row.startswith("--describe ")
                            for row in log.read_text().splitlines()[offset:]
                        ):
                            await asyncio.sleep(0.01)
                    assert not any(
                        row.startswith(("published ", "--calls "))
                        for row in log.read_text().splitlines()[offset:]
                    )
                    start = await edit(ORIGINAL)
                    print("save interval", round(1000 * (start - first)))
                fresh = await recover(expected)
                elapsed = round(1000 * (monotonic() - start))
                await asyncio.sleep(0.45)
                assert await sample(expected) == fresh
                events = counts(log, offset, fresh)
                print("phase", phase, events, "ms", elapsed)
                assert not events["failed"] and assets.read_bytes() == initial
                if phase in ("isolated", "overlap"):
                    assert fresh not in seen and events["published"] == 1
                if phase == "overlap":
                    assert events["cancelled"] >= 1
                seen.add(fresh)
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


async def run(cache: Path, base: Path) -> None:
    tool = shutil.which("dotnet")
    assert tool
    dotnet = Path(tool)
    checkout = cache / "cycle05/roots/serilog-4.2.0"
    helper = cache / "cycle75/csharp/out/bin/RoslynProject/release"
    control = base / "reference"
    serilog(control, dotnet, checkout)
    columns = reference(control, dotnet, helper / "RoslynProject.dll")
    for trial in range(1, 4):
        for policy, cycle in (("current", "cycle78"), ("delayed", "cycle80")):
            print("policy", policy, trial)
            python = cache / cycle / "single/bin/python"
            await exercise(base / str(trial) / policy, python, dotnet, checkout, helper, columns)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
