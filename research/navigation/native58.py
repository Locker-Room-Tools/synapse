"""Replay replacement of approved external tools while a semantic monitor is running."""

import asyncio
import json
import os
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from mcp import ClientSession
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from research.navigation import native23, native51
from research.navigation.host57 import discover
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route, unavailable
from research.navigation.native57 import ENTRY
from synapse.core.semantics import RustProducer, Snapshot
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.semantic import Batch
from synapse.core.watch.supervisor import request_watch_stop
from synapse.mcp.instructions import SERVER_INSTRUCTIONS
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools
from synapse.mcp.workspace import configure_workspace


def identity(path: Path) -> tuple[int, ...]:
    stat = path.lstat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def prepare(cache: Path, base: Path, rust: bool) -> tuple[Path, Path, Path]:
    root, tools = base / "repo", base / "tools"
    tools.mkdir(parents=True)
    trace = base / "invocations"
    trace.touch()
    os.environ.update(
        SYNAPSE_TRUSTED_WORKSPACE=str(root), REPLAY_TOOL_DIRS=str(tools), REPLAY_TRACE=str(trace)
    )
    if rust:
        native23.setup(root)
        os.environ["CARGO_TARGET_DIR"] = str(root / "target")
        os.environ["REPLAY_LIB"] = os.environ.get("DYLD_LIBRARY_PATH", "")
        tool = tools / "rust-analyzer"
        shutil.copy(cache / "cycle09/bin/rust-analyzer", tool)
        source = root / native23.CLIENT
        replacement = """#!/bin/sh
if [ "$1" = "--version" ]; then echo "rust-analyzer fixture"; exit 0; fi
if [ "$1" != "--help" ]; then echo "${1:-lsp}" >> "$REPLAY_TRACE"; fi
export DYLD_LIBRARY_PATH="$REPLAY_LIB"
exec "$REPLAY_ORIGINAL" "$@"
"""
    else:
        root.mkdir()
        (root / "tsconfig.json").write_text(json.dumps(native51.CONFIG))
        for name, body in native51.FILES.items():
            (root / name).write_text(body)
        package = tools / "typescript"
        shutil.copytree(cache / "cycle31/tools/node_modules/typescript", package)
        tool = package / "lib/typescript.js"
        source = root / "render.tsx"
        replacement = """require("node:fs").appendFileSync(process.env.REPLAY_TRACE, "load\\n");
module.exports = {version: "fixture"};
"""
    original = base / "original"
    shutil.copy(tool, original)
    os.environ["REPLAY_ORIGINAL"] = str(original)
    other = base / "replacement"
    substitute = other / tool.relative_to(tools)
    substitute.parent.mkdir(parents=True)
    if not rust:
        (other / "typescript/package.json").write_text('{"name":"typescript","version":"fixture"}')
    substitute.write_text(replacement)
    substitute.chmod(0o700)
    return tool, substitute, source


async def exercise(cache: Path, base: Path, language: str, guarded: bool) -> None:
    rust = language == "rust"
    label = language + (" guarded" if guarded else " original")
    python = cache / "cycle57/venv/bin/python"
    root, other = base / "repo", base / "replacement"
    trace, original = base / "invocations", base / "original"
    tool, substitute, source = prepare(cache, base, rust)
    if rust:
        caller, target, line = "run", "choose", 1
        provider, version = "rust-analyzer", "1.92.0 (ded5c06c 2025-12-08)"
    else:
        caller, target, line = "render", "blue", 7
        provider, version = "TypeScript", "6.0.3"
    body = source.read_text()
    configure_workspace(root)
    host = discover(root)
    assert host
    pinned = identity(tool)
    inputs, produce = host._inputs, host._produce
    export = RustProducer._export
    pause, reached, resume = Event(), Event(), Event()

    def check() -> None:
        if guarded and identity(tool) != pinned:
            raise ValueError("Selected tool changed")

    def capture() -> tuple[str, Mapping[str, bytes]]:
        check()
        return inputs()

    def gate() -> None:
        if pause.is_set():
            reached.set()
            assert resume.wait(20)
            check()

    async def after_scip(
        worker: RustProducer, snap: Snapshot, raw: Mapping[str, bytes], cancel: Event
    ) -> Batch:
        batch = await export(worker, snap, raw, cancel)
        gate()
        return batch

    def analyze(snap: Snapshot, raw: Mapping[str, bytes], cancel: Event) -> Batch:
        check()
        result = produce(snap, raw, cancel)
        if not rust:
            gate()
        return result

    host._inputs, host._produce = capture, analyze
    server = FastMCP("synapse", instructions=SERVER_INSTRUCTIONS)
    register_tools(server, ToolProfile.DEFAULT, workspace=host)
    generations: set[str] = set()

    async def verified(client: ClientSession, state: str, *, same: bool = False) -> str:
        generation = await route(client, keys, [line], provider)
        result = json.loads(await call(client, None, symbols=keys, mode="path"))
        coverage = result["coverage"]
        assert coverage["version"] == version and coverage["generation"] == generation
        assert (generation in generations) == same
        generations.add(generation)
        print(label, state, provider, version, generation)
        return generation

    async def structural(state: str) -> None:
        async with session(python, root, root, False, entry=ENTRY) as fresh:
            result = json.loads(await call(fresh, None, symbols=keys, mode="path"))
            assert result["coverage"]["scope"] == "indexed-exact-scoped-calls"
            assert "generation" not in result["coverage"]
            print(label, state, "fresh structural")

    async def edit(n: int) -> None:
        text = f"{target}() + {n}"
        save(source, body.replace(target + "()", text))
        await native51.visible(active, keys[0], text)
        print(label, "visible", text)

    async def failed() -> None:
        async with asyncio.timeout(30):
            while not host.error:
                await asyncio.sleep(0.03)
        await unavailable(active, keys)
        print(label, "unavailable", host.error[:100])

    try:
        async with create_connected_server_and_client_session(server) as active:
            ids = orient_handles(await call(active, None, terms=[caller, target]))
            keys = [
                next(h for (name, _, _), h in ids.items() if name == n) for n in (caller, target)
            ]
            with patch.object(RustProducer, "_export", after_scip), host.watch():
                first = await verified(active, "initial")
                if guarded:
                    with patch.dict(os.environ, REPLAY_TOOL_DIRS=str(other)):
                        await structural("changed default")
                        assert await verified(active, "pinned", same=True) == first
                        await edit(1)
                        await verified(active, "pinned after edit")
                    assert not trace.read_text()
                else:
                    tool.unlink()
                    await structural("removed")
                    assert await verified(active, "unchanged", same=True) == first
                    await edit(1)
                    await failed()
                    shutil.copy(original, tool)
                    await asyncio.sleep(0.6)
                    await unavailable(active, keys)
                    await edit(2)
                    await verified(active, "restored after edit")
                pause.set()
                await edit(3)
                try:
                    assert await asyncio.to_thread(reached.wait, 60), host.error
                    pending = host._pending
                    assert pending
                    await unavailable(active, keys)
                    substitute.replace(tool)
                finally:
                    resume.set()
                await asyncio.to_thread(pending.result, 60)
                if guarded:
                    await failed()
                else:
                    assert not host.error, host.error
                    await verified(active, "replaced during job")
                print(label, "replacement invocations during job", trace.read_text().splitlines())
                assert trace.read_text().splitlines() == (["lsp"] if rust and not guarded else [])
                trace.write_text("")
                await structural("incompatible")
                assert trace.read_text().splitlines() == ([] if rust else ["load"])
                trace.write_text("")
                await edit(4)
                if rust and not guarded:
                    await verified(active, "replacement after edit")
                else:
                    await failed()
                calls = trace.read_text().splitlines()
                print(label, "replacement invocations after edit", calls)
                assert calls == ([] if guarded else ["scip", "lsp"] if rust else ["load"])
                original.replace(tool)
                if guarded:
                    await failed()
        async with session(python, root, root, True, entry=ENTRY) as restarted:
            await verified(restarted, "restored restart")
            await native51.visible(restarted, keys[0], target + "() + 4")
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


async def run(cache: Path, base: Path) -> None:
    data = base / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    shutil.copytree(cache / "cycle09/batch/node_modules", data / "scip/node_modules")
    (data / "typescript").mkdir()
    shutil.copy("backends/typescript/calls.cjs", data / "typescript")
    for language in ("typescript", "rust"):
        for guarded in (False, True):
            await exercise(cache, base / f"{language}-{guarded}", language, guarded)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
