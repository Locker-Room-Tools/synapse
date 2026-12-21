"""POSIX stdio ownership control with two SDK clients and two server processes."""

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP

from research.navigation import native19, native23
from research.navigation.native24 import Case, call, check_path, describe, orient_handles
from synapse.core.indexing import index_workspace
from synapse.core.semantics import Evidence, GoProducer, RustProducer, Snapshot
from synapse.core.watch import (
    SemanticWorkspace,
    ensure_watch_daemon,
    read_watch_status,
    wait_for_watch_to_stop,
)
from synapse.core.watch.state import pid_is_running
from synapse.core.watch.supervisor import request_watch_stop
from synapse.mcp.instructions import SERVER_INSTRUCTIONS
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools
from synapse.mcp.workspace import configure_workspace

MODULE = "research.navigation.native25"
REPO = Path(__file__).resolve().parents[2]


def producer(tools: list[Path]) -> GoProducer | RustProducer:
    if len(tools) == 1:
        return GoProducer(tools[0])
    analyzer, node, decoder = tools
    return RustProducer(analyzer, node, decoder)


def serve(root: Path, control: Path, tools: list[Path]) -> None:
    configure_workspace(root)
    backend = producer(tools)
    case = describe(root, backend)

    def produce(
        snap: Snapshot, data: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        # The driver holds the first export outside the project until both clients are ready.
        while not (control / "release").exists():
            if cancel.wait(0.02):
                return {}
        try:
            batch = backend(snap, data, cancel)
        except ValueError as exc:
            save(control / "error", str(exc))
            raise
        if not cancel.is_set():
            save(control / "generation", snap.generation)
        return batch

    host = SemanticWorkspace(
        root,
        provider=case.provider,
        version=case.version,
        path_languages=(case.language,),
        inputs=lambda: (case.build, {f: (root / f).read_bytes() for f in case.data}),
        produce=produce,
    )
    server = FastMCP("synapse", instructions=SERVER_INSTRUCTIONS)
    register_tools(server, ToolProfile.DEFAULT, workspace=host)
    (control / "pid").write_text(str(os.getpid()))
    with host.watch():
        server.run(transport="stdio")
    assert host.current() is None
    (control / "closed").touch()


@asynccontextmanager
async def session(args: list[str], log: Path) -> AsyncIterator[ClientSession]:
    async def check_protocol(message: object) -> None:
        if isinstance(message, Exception):
            raise message

    params = StdioServerParameters(
        command=sys.executable,
        args=["-P", "-m", *args],
        cwd=REPO,
        env={**os.environ, "PYTHONPATH": str(REPO), "_SYNAPSE_PROBE": "1"},
    )
    with log.open("w") as err:
        async with (
            stdio_client(params, errlog=err) as (reader, writer),
            ClientSession(reader, writer, message_handler=check_protocol) as client,
        ):
            await client.initialize()
            yield client


async def peer(root: Path) -> None:
    async with session(
        ["synapse", "serve", "--workspace", str(root)], root.parent / "plain.log"
    ) as client:
        for line in sys.stdin:
            print(await call(client, None, **json.loads(line)), flush=True)


@asynccontextmanager
async def plain_client(root: Path) -> AsyncIterator[asyncio.subprocess.Process]:
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        MODULE,
        "peer",
        str(root),
        cwd=REPO,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        yield child
    finally:
        assert child.stdin
        child.stdin.close()
        assert await asyncio.wait_for(child.wait(), 15) == 0


async def query(child: asyncio.subprocess.Process, **args: object) -> str:
    assert child.stdin and child.stdout
    child.stdin.write((json.dumps(args) + "\n").encode())
    await child.stdin.drain()
    reply = await asyncio.wait_for(child.stdout.readline(), 15)
    assert reply, "Structural client closed"
    return reply.decode().rstrip("\n")


async def route(
    client: ClientSession, root: Path, control: Path, case: Case, keys: list[str]
) -> str:
    endpoints = keys[::2]
    while True:
        wire = await call(client, None, symbols=endpoints, mode="path", focus="source")
        if json.loads(wire)["status"] != "unavailable":
            break
        await asyncio.sleep(0.05)
    generation = (control / "generation").read_text()
    check_path(wire, case, keys, generation)
    via = await call(client, root, symbols=keys, mode="path", focus="source")
    check_path(via, case, keys, generation)
    return generation


def save(path: Path, text: str) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(text)
    temp.replace(path)


async def visible(child: asyncio.subprocess.Process, term: str, expected: str) -> float:
    start = monotonic()
    while monotonic() - start < 10:
        handles = orient_handles(await query(child, terms=[term]))
        keys = [h for (name, _, _), h in handles.items() if name == term]
        if keys:
            reply = json.loads(await query(child, symbols=keys, focus="source"))
            if any(expected in item.get("src", {}).get("text", "") for item in reply["symbols"]):
                return round((monotonic() - start) * 1000, 1)
        await asyncio.sleep(0.025)
    raise TimeoutError(expected)


async def analyzer_pid(server: int) -> int:
    while True:
        listing = subprocess.check_output(["ps", "-A", "-o", "pid=,ppid=,pgid=,comm="], text=True)
        for line in listing.splitlines():
            pid, parent, group, command = line.split(maxsplit=3)
            if int(parent) == server and pid == group and Path(command).name == "rust-analyzer":
                return int(pid)
        await asyncio.sleep(0.03)


def group_exists(pid: int) -> bool:
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return False
    return True


async def exercise(base: Path, tools: list[Path]) -> None:
    root = base / "project"
    control = base / "control"
    control.mkdir(parents=True)
    rust = len(tools) == 3
    if rust:
        native23.setup(root)
    else:
        native19.fixture(root)
    case = describe(root, producer(tools))
    other = base / "other"
    other.mkdir()
    (other / "sample.py").write_text("def entry(): return leaf()\ndef leaf(): return 1\n")
    for folder in (root, other):
        assert not index_workspace(folder).failed_files
    args = [MODULE, "serve", str(root), str(control), *map(str, tools)]
    terms = [name for name, _, _ in case.nodes]
    try:
        watcher = ensure_watch_daemon(root)
        assert watcher.backend == "shared-events"
        async with plain_client(root) as child:
            page = await query(child, terms=terms)
            handles = orient_handles(page)
            keys = [handles[n] for n in case.nodes]
            source = await query(child, symbols=[keys[0]], focus="source")
            structural = await query(child, symbols=keys[::2], mode="path")
            assert json.loads(structural)["coverage"]["scope"] == "indexed-exact-scoped-calls"
            async with session(args, control / "server.log") as client:
                pid = int((control / "pid").read_text())
                assert {t.name for t in (await client.list_tools()).tools} == {
                    "synapse_orient",
                    "synapse_inspect",
                }
                assert await call(client, None, terms=terms) == page
                assert await call(client, None, symbols=[keys[0]], focus="source") == source
                assert (
                    json.loads(await call(client, None, symbols=keys[::2], mode="path"))["status"]
                    == "unavailable"
                )
                foreign = orient_handles(await call(client, other, terms=["entry", "leaf"]))
                pair = [foreign["entry", "sample.py", 1], foreign["leaf", "sample.py", 2]]
                external = json.loads(await call(client, other, symbols=pair, mode="path"))
                assert (
                    external["status"] == "found"
                    and external["coverage"]["scope"] == "indexed-exact-scoped-calls"
                )
                release = control / "release"
                release.touch()
                first = await route(client, root, control, case, keys)
                print(case.language, "default and absolute routes verified", flush=True)
                if rust:
                    save(root / "engine/src/fast.rs", "pub fn value() -> u32 { 33 }\n")
                    ms = await visible(child, "value", "{ 33 }")
                    async with asyncio.timeout(30):
                        active = await analyzer_pid(pid)
                    assert pid_is_running(active)
                    print("Rust source ms", ms, "disconnect during analyzer", active, flush=True)
                else:
                    factory = root / native19.FACTORY
                    original = native19.FILES[native19.FACTORY]
                    release.unlink()
                    save(factory, original.replace("Blue", "Green"))
                    ms = await visible(child, "Make", "Make() Green")
                    assert (
                        json.loads(await call(client, None, symbols=keys[::2], mode="path"))[
                            "status"
                        ]
                        == "unavailable"
                    )
                    release.touch()
                    green = [*keys[:2], handles["Run", native19.METHODS, 8]]
                    second = await route(client, root, control, case, green)
                    assert first != second
                    assert (
                        json.loads(await call(client, None, symbols=keys[::2], mode="path"))[
                            "status"
                        ]
                        == "not-found"
                    )
                    save(factory, original.replace("Blue", "Missing"))
                    while not (control / "error").exists():
                        await asyncio.sleep(0.025)
                    assert (control / "error").read_text() == "Incomplete or changed Go package"
                    assert (
                        json.loads(await call(client, None, symbols=green[::2], mode="path"))[
                            "status"
                        ]
                        == "unavailable"
                    )
                    await visible(child, "Make", "Make() Missing")
                    assert await call(client, None, symbols=[keys[0]], focus="source") == source
                    save(factory, original)
                    assert await route(client, root, control, case, keys) not in (first, second)
                    print(
                        "Go source ms", ms, "Green, failure and Blue recovery verified", flush=True
                    )
                closing = monotonic()
            assert (control / "closed").is_file() and not pid_is_running(pid)
            if rust:
                while group_exists(active) and monotonic() - closing < 5:
                    await asyncio.sleep(0.025)
                assert not group_exists(active)
            print(
                case.language, "shutdown ms", round(1000 * (monotonic() - closing), 1), flush=True
            )
            assert await query(child, symbols=[keys[0]], focus="source") == source
            if rust:
                save(root / "engine/src/fast.rs", "pub fn value() -> u32 { 22 }\n")
                await visible(child, "value", "{ 22 }")
                (control / "closed").unlink()
                async with session(args, control / "restart.log") as fresh:
                    restarted = int((control / "pid").read_text())
                    assert restarted != pid
                    assert await route(fresh, root, control, case, keys) != first
                assert (control / "closed").exists() and not pid_is_running(restarted)
                print("Rust route recovered in a fresh server", flush=True)
            else:
                save(root / native19.FACTORY, original.replace("Blue", "Green"))
                await visible(child, "Make", "Make() Green")
            assert (root / case.nodes[0][1]).read_bytes() == case.data[case.nodes[0][1]]
            status = read_watch_status(root)
            assert (
                status.running
                and status.pid == watcher.pid
                and status.shared_session == watcher.shared_session
            )
            print(case.language, "peer observed edit on same shared watcher", flush=True)
    finally:
        for folder in (root, other):
            request_watch_stop(folder)
            assert wait_for_watch_to_stop(folder)


async def run(tools: list[Path]) -> None:
    if os.name != "posix":
        raise RuntimeError("The child process group check requires POSIX")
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
                await exercise(base / "go", tools[:1])
                await exercise(base / "rust", tools[1:])


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve(Path(sys.argv[2]), Path(sys.argv[3]), list(map(Path, sys.argv[4:])))
    elif sys.argv[1] == "peer":
        asyncio.run(peer(Path(sys.argv[2])))
    else:
        asyncio.run(run([Path(s).resolve() for s in sys.argv[1:5]]))
