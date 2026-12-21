"""Exercise one TypeScript service per trusted root with the cycle 52 captures."""

import asyncio
import json
import os
import shutil
import sys
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from typing import Any, Literal
from unittest.mock import patch

from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import group_exists, save
from research.navigation.native26 import session
from research.navigation.native51 import visible
from research.navigation.native52 import NEAR, Frame, Sources, codec_frames, frames, run, verify
from research.navigation.worker53 import Worker
from synapse.core.semantics import Snapshot, TypeScriptCalls
from synapse.core.watch import SemanticWorkspace, wait_for_watch_to_stop
from synapse.core.watch.project import _inputs
from synapse.core.watch.semantic import Batch
from synapse.core.watch.supervisor import request_watch_stop
from synapse.mcp.instructions import SERVER_INSTRUCTIONS
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools

type Expected = list[tuple[Sources, dict[str, Any]]]


def reference(root: Path, compiler: Path, cases: list[Frame]) -> Expected:
    rows = run(root, compiler, "fresh", cases)["results"]
    expected = []
    for frame, row in zip(cases, rows, strict=True):
        verify(frame, row["evidence"])
        expected.append((frame[1], row["evidence"]))
    return expected


def bursts(root: Path, compiler: Path, cases: Expected) -> None:
    with closing(Worker(root, compiler)) as worker:
        for repeat in range(3):
            times = []
            for n, (sources, expected) in enumerate(cases):
                row = worker.request(f"{repeat}-{n}", sources)
                assert row["evidence"] == expected, (repeat, n)
                times.append(row["ms"])
            memory = worker.request("sample", {}, action="memory")
            print(
                root.name,
                repeat + 1,
                "ms",
                [round(v, 1) for v in times],
                "warm median",
                round(median(times[1:]), 1),
                "heap/RSS MiB",
                *(round(memory[k] / 2**20, 1) for k in ("heapUsed", "rss")),
            )
        assert len(worker.pids) == 1
        assert worker.evicted.wait(worker.idle + 3)
        assert not group_exists(worker.pids[0])
        sources, expected = cases[0]
        start = monotonic()
        row = worker.request("resume", sources)
        assert row["evidence"] == expected and len(set(worker.pids)) == 2
        print(
            root.name,
            "evicted, resumed work/roundtrip ms",
            round(row["ms"], 1),
            round((monotonic() - start) * 1000, 1),
        )


def isolation(root: Path, compiler: Path, cases: Expected) -> None:
    other = root.with_name("second")
    other.mkdir()
    (second,) = reference(other, compiler, [frames()[4]])
    with closing(Worker(root, compiler)) as first, closing(Worker(other, compiler)) as peer:
        sources, expected = cases[0]
        assert first.request("start", sources)["evidence"] == expected
        assert peer.request("start", second[0])["evidence"] == second[1]
        assert first.request("other", second[0], workspace=other)["rejected"]
        assert first.request("repeat", sources)["evidence"] == expected
        assert first.pids != peer.pids
        first.close()
        assert peer.request("repeat", second[0])["evidence"] == second[1]
        assert len(peer.pids) == 1
        print("distinct roots, conflicting exports and wrong-root rejection verified")


async def live(
    root: Path,
    compiler: Path,
    cases: Expected,
    python: Path,
    mode: Literal["fresh", "resident", "service"],
    *,
    faults: bool = False,
) -> None:
    fresh = mode == "fresh"
    for name, text in cases[0][0].items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    node = shutil.which("node")
    assert node
    query = TypeScriptCalls(
        Path(node).resolve(), Path("backends/typescript/calls.cjs").resolve(), compiler
    )
    worker = Worker(root, compiler)
    if mode == "resident":
        worker.mode = "fresh"
    delayed = Event()
    action = "analyze"
    job_times: dict[str, float] = {}

    def produce(snap: Snapshot, raw: Mapping[str, bytes], cancel: Event) -> Batch:
        nonlocal action
        fault, action = action, "analyze"
        texts = {k: v.decode() for k, v in raw.items()}
        expected = next(ref for data, ref in cases if data == texts)
        start = monotonic()
        if fresh:
            batch = query(snap, raw, cancel)
            job_times[snap.generation] = (monotonic() - start) * 1000
            evidence = expected
        else:
            reply = worker.request(snap.generation, texts, cancel=cancel, action=fault)
            evidence = reply["evidence"]
            assert evidence == expected
        if evidence["error"]:
            raise ValueError(evidence["error"])
        result = TypeScriptCalls.decode(
            snap,
            raw,
            texts,
            json.dumps(dict(version=snap.version, calls=evidence["calls"])).encode(),
        )
        if fresh:
            assert result == batch
            return batch
        job_times[snap.generation] = (monotonic() - start) * 1000
        if fault == "late":
            delayed.set()
            assert cancel.wait(10)
        return result

    host = SemanticWorkspace(
        root,
        provider="TypeScript",
        version=TypeScriptCalls.VERSION,
        path_languages=("typescript", "tsx"),
        inputs=lambda: ("tsconfig.json", _inputs(root, "tsconfig.json")),
        produce=produce,
    )
    server = FastMCP("synapse", instructions=SERVER_INSTRUCTIONS)
    register_tools(server, ToolProfile.DEFAULT, workspace=host)
    try:
        async with (
            session(python, root, None, False) as plain,
            create_connected_server_and_client_session(server) as active,
        ):
            ids = orient_handles(await call(plain, None, terms=["render", "blue", "green"]))
            render = ids["render", "render.tsx", 7]
            keys = {"blue": ids["blue", "leaf.ts", 1], "green": ids["green", "leaf.ts", 2]}
            source = root / "render.tsx"

            async def path(name: str, *, pending: bool = False) -> str:
                async with asyncio.timeout(12):
                    while True:
                        row = json.loads(
                            await call(active, root, symbols=[render, keys[name]], mode="path")
                        )
                        assert row["coverage"]["scope"] == "verified-backend-calls"
                        if row["status"] == "found":
                            assert not pending and row["hops"][0]["res"] == "backend"
                            return str(row["coverage"]["generation"])
                        assert row["status"] in ("unavailable", "stale") and "hops" not in row, row
                        if pending:
                            return ""
                        await asyncio.sleep(0.02)

            async def edit(name: str) -> str:
                async def observe_source() -> float:
                    await visible(plain, render, name + "()")
                    return monotonic() - start

                start = monotonic()
                save(source, cases[int(name == "green")][0]["render.tsx"])
                async with asyncio.TaskGroup() as tasks:
                    source_task = tasks.create_task(observe_source())
                    generation = await path(name)
                    elapsed = monotonic() - start
                print(
                    mode,
                    name,
                    "worker/source/path ms",
                    round(job_times[generation], 1),
                    round(1000 * source_task.result(), 1),
                    round(1000 * elapsed, 1),
                )
                return generation

            async def failed(reason: str) -> None:
                async with asyncio.timeout(10):
                    while not host.error:
                        await asyncio.sleep(0.02)
                    assert reason in host.error, host.error
                    await path("blue", pending=True)

            start = monotonic()
            with closing(worker), host.watch():
                generation = await path("blue")
                print(mode, "first path ms", round((monotonic() - start) * 1000, 1))
                for name in ("green", "blue") * 4:
                    changed = await edit(name)
                    assert generation != changed
                    generation = changed
                if fresh:
                    return
                assert len(worker.pids) == 1
                if not faults:
                    memory = worker.request("sample", {}, action="memory")
                    print(
                        mode,
                        "heap/RSS MiB",
                        *(round(memory[k] / 2**20, 1) for k in ("heapUsed", "rss")),
                    )
                    return
                assert await asyncio.to_thread(worker.evicted.wait, 5)
                assert await path("blue") == generation and len(worker.pids) == 1
                await edit("green")
                assert len(worker.pids) == 2
                save(source, cases[2][0]["render.tsx"])
                await failed("2304")
                await visible(plain, render, "missing()")
                await edit("blue")
                action = "late"
                save(source, cases[1][0]["render.tsx"])
                assert await asyncio.to_thread(delayed.wait, 5), host.error
                action = "block"
                save(source, cases[0][0]["render.tsx"])
                assert await asyncio.to_thread(worker.blocked.wait, 5), host.error
                await path("green", pending=True)
                await visible(plain, render, "blue()")
                pid = worker.pids[-1]
                await edit("green")
                assert not group_exists(pid) and worker.pids[-1] != pid
                print("late reply withheld, blocked job cancelled, replacement verified")
                action = "crash"
                save(source, cases[0][0]["render.tsx"])
                await failed("worker exited 17")
                assert not group_exists(worker.pids[-1])
                await visible(plain, render, "blue()")
                host.invalidate()
                start = monotonic()
                await path("blue")
                print("forced restart to path ms", round((monotonic() - start) * 1000, 1))
                worker.blocked.clear()
                action = "block"
                save(source, cases[1][0]["render.tsx"])
                assert await asyncio.to_thread(worker.blocked.wait, 5), host.error
                await path("green", pending=True)
                start = monotonic()
            print("crash recovered, busy close ms", round((monotonic() - start) * 1000, 1))
            assert host.current() is None
            await visible(plain, render, "green()")
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


def main(cache: Path, base: Path) -> None:
    compiler = cache / "cycle31/tools/node_modules/typescript/lib/typescript.js"
    root = base / "mixed"
    root.mkdir()
    (root / NEAR).write_text('throw Error("disk")')
    cases = reference(root, compiler, frames())
    bursts(root, compiler, cases)
    real = base / "codec"
    bursts(real, compiler, reference(real, compiler, codec_frames(cache, real)))
    isolation(root, compiler, cases)
    (root / NEAR).unlink()
    with patch.dict(
        os.environ,
        SYNAPSE_DATA_DIR=str(base / "data"),
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_SHARED_WATCH="1",
        SYNAPSE_WATCH_EVENTS="1",
    ):
        python = cache / "cycle51/venv/bin/python"
        asyncio.run(live(root, compiler, cases, python, "fresh"))
        asyncio.run(live(root, compiler, cases, python, "service", faults=True))


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        main(Path(sys.argv[1]).resolve(), Path(tmp).resolve())
