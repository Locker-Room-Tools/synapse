"""Observe C# paths while an independent driver builds or changes output files."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from research.navigation import native77, native78
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native29 import route
from research.navigation.native51 import visible
from research.navigation.native76 import APP, FILE
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

HOST = Path(__file__).with_name("host79.py").resolve()
RULE = native78.CONDITION.replace(
    "Exists('Choice.flag')", "Exists('bin/Choice.flag') Or Exists('obj/Choice.flag')"
)


def build(dotnet: Path, root: Path, nested: bool, target: str) -> None:
    project = APP if nested else "App.csproj"
    subprocess.run(
        [dotnet, "build", project, "--no-restore", "-v:q", "-t:" + target],
        cwd=root,
        check=True,
        timeout=60,
    )


def counts(log: Path, start: int, generation: str) -> dict[str, int]:
    events = [line.split() for line in log.read_text().splitlines()[start:]]
    rows = [event[:2] for event in events]
    scheduled = [gen for event, gen in rows if event == "scheduled"]
    finished = [gen for event, gen in rows if event in ("cancelled", "failed", "published")]
    assert sorted(scheduled) == sorted(finished), rows
    if scheduled:
        assert ["published", generation] in rows, rows
    result = Counter(event for event, _ in rows)
    waits = []
    cancelled = None
    for event, _, stamp in events:
        if event == "cancelled":
            cancelled = float(stamp)
        elif event == "scheduled" and cancelled is not None:
            waits.append(round(1000 * (float(stamp) - cancelled)))
            cancelled = None
    assert len(waits) == result["cancelled"]
    return {
        key: result[key]
        for key in ("--describe", "--calls", "scheduled", "cancelled", "failed", "published")
    } | {"max_wait_ms": max(waits, default=0)}


async def run(base: Path, old: Path, wheel: Path, nested: bool, extended: bool = False) -> None:
    tool = shutil.which("dotnet")
    assert tool
    dotnet = Path(tool)
    root, control, data = base / "live", base / "reference", base / "data"
    log = base / "events"
    shutil.copytree(old / "csharp/out/bin/RoslynProject/release", data / "roslyn")
    os.environ.update(SYNAPSE_DATA_DIR=str(data), REPLAY_LOG=str(log))
    os.environ.pop("REPLAY_ENTRIES", None)
    if nested:
        os.environ["REPLAY_ENTRIES"] = json.dumps([APP])
    python = wheel / ("nested" if nested else "single") / "bin/python"
    caller = FILE if nested else "Program.cs"
    library = Path("lib" if nested else ".")
    for folder in (root, control):
        native78.setup(folder, dotnet, nested)
        (folder / library / "Choice.targets").write_text(RULE)
    build(dotnet, root, nested, "Build")
    assert native77.reference(control, dotnet, nested=nested)[0] == 22
    assets = {path: path.read_bytes() for path in root.rglob("project.assets.json")}
    assert len(assets) == (3 if nested else 1)
    try:
        async with session(python, root, root, True, entry=HOST) as client:

            async def handle(file: str, name: str) -> str:
                ids = orient_handles(await call(client, None, terms=[name], path_scope=file))
                return ids[name, file, 2]

            start = await handle(caller, "Start")
            picks = {
                11: await handle(str(library / "Extra.cs"), "Pick"),
                22: await handle(str(library / "Base.cs"), "Pick"),
            }
            generation = await route(client, [start, picks[22]], [2])
            await asyncio.sleep(0.4)
            assert counts(log, 0, generation)["published"] >= 1
            expected = 22
            marker = "Library.Pick(1)"

            async def sample() -> str | None:
                source = json.loads(await call(client, None, symbols=[start], focus="source"))
                assert marker in source["symbols"][0]["src"]["text"]
                current = None
                for value, target in picks.items():
                    pair = [start, target]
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
                        if value == expected:
                            reads["gap"] += 1
                    elif value != expected:
                        assert page["status"] == (
                            "outside-build" if value == 11 else "not-found"
                        ), page
                    else:
                        assert (
                            page["status"] == "found" and [n["h"] for n in page["nodes"]] == pair
                        ), page
                        (hop,) = page["hops"]
                        assert (
                            hop["res"] == "backend" and hop["file"] == caller and hop["line"] == 2
                        )
                        assert hop["column"] == native77.ENTRY.splitlines()[1].index("Pick") + 1
                        assert marker in json.dumps(page["src"])
                        current = coverage["generation"]
                        reads["hit"] += 1
                return current

            phases = (
                "quiet",
                "Build",
                "Rebuild",
                "churn",
                "idle",
                "bin+",
                "bin-",
                "obj+",
                "obj-",
                "edit",
            )
            for phase in phases + (("sustained",) if extended else ()):
                reads: Counter[str] = Counter()

                offset = len(log.read_text().splitlines())
                if phase in ("Build", "Rebuild"):
                    task = asyncio.create_task(
                        asyncio.to_thread(build, dotnet, root, nested, phase)
                    )
                    while not task.done():
                        await sample()
                        await asyncio.sleep(0.05)
                    await task
                elif phase == "quiet":
                    for _ in range(10):
                        assert await sample() == generation
                elif phase in ("churn", "idle", "sustained"):
                    sustained = phase == "sustained"
                    if sustained:
                        flag = library / "bin" / native78.FLAG
                        (control / flag).touch()
                        assert native77.reference(control, dotnet, nested=nested)[0] == 11
                    for i in range(32 if sustained else 12):
                        if i:
                            await asyncio.sleep(0.2 if sustained else 0.25)
                        if sustained and i == 8:
                            (root / flag).touch()
                            expected = 11
                        path = root / library / ("bin" if i % 4 < 2 else "obj") / "unrelated.tmp"
                        if i % 2:
                            path.unlink()
                        else:
                            path.touch()
                        if phase != "idle":
                            await sample()
                    assert any(
                        row.startswith("--describe ")
                        for row in log.read_text().splitlines()[offset:]
                    )
                elif phase == "edit":
                    body = native77.ENTRY.replace(marker, marker + " + 0")
                    marker += " + 0"
                    save(control / caller, body)
                    assert native77.reference(control, dotnet, nested=nested)[0] == expected
                    save(root / caller, body)
                else:
                    flag = library / phase[:-1] / native78.FLAG
                    enabled = phase.endswith("+")
                    for folder in (control, root):
                        if enabled:
                            (folder / flag).touch()
                        else:
                            (folder / flag).unlink()
                        if folder == control:
                            expected, sources = native77.reference(control, dotnet, nested=nested)
                            assert expected == (11 if enabled else 22)
                            assert (str(library / "Extra.cs") in sources) == enabled
                stopped = monotonic()
                during = reads.copy()
                if phase == "edit":
                    await visible(client, start, marker)
                async with asyncio.timeout(60):
                    while not (fresh := await sample()):
                        await asyncio.sleep(0.06)
                delay = round(1000 * (monotonic() - stopped))
                await asyncio.sleep(0.45)
                assert await sample() == fresh
                events = counts(log, offset, fresh)
                if phase == "quiet":
                    assert not any(events.values())
                if phase[-1] in "+-" or phase in ("edit", "sustained"):
                    assert fresh != generation and reads["gap"]
                assert all(path.read_bytes() == body for path, body in assets.items())
                print(
                    "phase",
                    phase,
                    expected,
                    events,
                    "during",
                    dict(during),
                    "total",
                    dict(reads),
                    "ms",
                    delay,
                )
                generation = fresh

            if extended:
                offset = len(log.read_text().splitlines())

                async def wait_for(event: str) -> None:
                    async with asyncio.timeout(5):
                        while not any(
                            row.startswith(event + " ")
                            for row in log.read_text().splitlines()[offset:]
                        ):
                            await asyncio.sleep(0.01)

                output = root / library / "obj" / "shutdown.tmp"
                output.touch()
                await wait_for("--describe")
                output.unlink()
                await wait_for("cancelled")
                assert await sample() is None
                closing = monotonic()
        if extended:
            shutdown = log.read_text().splitlines()[offset:]
            assert shutdown[-1].startswith("shutdown ") and not any(
                row.startswith("published ") for row in shutdown
            ), shutdown
            print(
                "shutdown ms",
                round(1000 * (monotonic() - closing)),
                [row.split()[0] for row in shutdown],
            )
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(
            run(
                Path(tmp).resolve(),
                Path(sys.argv[1]).resolve(),
                Path(sys.argv[2]).resolve(),
                "--nested" in sys.argv,
                "--extended" in sys.argv,
            )
        )
