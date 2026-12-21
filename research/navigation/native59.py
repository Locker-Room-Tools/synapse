"""Exercise late tool changes at real launch sites using disposable host copies."""

import asyncio
import json
import os
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any
from unittest.mock import patch

from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from research.navigation.host57 import discover
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route
from research.navigation.native51 import visible
from research.navigation.native57 import ENTRY
from research.navigation.native58 import identity, prepare
from synapse.core.semantics import rust, typescript
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.mcp.instructions import SERVER_INSTRUCTIONS
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools
from synapse.mcp.workspace import configure_workspace


async def exercise(cache: Path, base: Path, language: str) -> None:
    is_rust = language == "rust"
    tool, substitute, source = prepare(cache, base, is_rust)
    root, trace = base / "repo", base / "invocations"
    data = base / "data"
    node = base / "node"
    node.write_text('#!/bin/sh\nexec "$REPLAY_NODE" "$@"\n')
    node.chmod(0o700)
    os.environ.update(SYNAPSE_DATA_DIR=str(data), PATH=str(base) + os.pathsep + os.environ["PATH"])
    if is_rust:
        shutil.copytree(cache / "cycle09/batch/node_modules", data / "scip/node_modules")
        dependency = data / "scip/node_modules/@scip-code/scip/dist/scip_pb.js"
        caller, target, line, provider = "run", "choose", 1, "rust-analyzer"
    else:
        (data / "typescript").mkdir(parents=True)
        shutil.copy("backends/typescript/calls.cjs", data / "typescript")
        dependency = tool.parent / "lib.es5.d.ts"
        caller, target, line, provider = "render", "blue", 7, "TypeScript"
    files = {"entry": tool, "runtime": node, "decoder" if is_rust else "library": dependency}
    if not is_rust:
        files["driver"] = data / "typescript/calls.cjs"
    configure_workspace(root)
    python = cache / "cycle57/venv/bin/python"
    body = source.read_text()
    edits = 0

    async def trial(part: str, mode: str) -> None:
        nonlocal edits
        host = discover(root)
        assert host
        inputs = host._inputs
        watched = [tool] if mode == "entry-only" else list(files.values())
        pinned = {file: identity(file) for file in watched}
        trace.write_text("")
        victim = files[part]
        saved = base / "saved"
        replacement = base / "next"
        if part == "entry":
            shutil.copy(substitute, replacement)
        elif part == "runtime":
            replacement.write_text(
                '#!/bin/sh\necho runtime >> "$REPLAY_TRACE"\nexec "$REPLAY_NODE" "$@"\n'
            )
            replacement.chmod(0o700)
        else:
            marker = {
                "decoder": (
                    'import {appendFileSync} from "node:fs"; '
                    'appendFileSync(process.env.REPLAY_TRACE, "decoder\\n");'
                ),
                "driver": (
                    'require("node:fs").appendFileSync(process.env.REPLAY_TRACE, "driver\\n");'
                ),
                "library": "declare const cycle59: MissingCycle59;",
            }[part]
            replacement.write_text(victim.read_text() + "\n" + marker + "\n")

        def check() -> None:
            for file, stamp in pinned.items():
                if identity(file) != stamp:
                    raise ValueError(f"Changed {file.name}")

        def capture() -> tuple[str, Mapping[str, bytes]]:
            check()
            return inputs()

        host._inputs = capture
        reached, release = Event(), Event()
        dispatched = []
        module, name = (rust, "async_process") if is_rust else (typescript, "run_helper")
        launch = getattr(module, name)

        def intercept(*args: Any, **kwargs: Any) -> Any:
            selected = not is_rust or (kwargs.get("lsp") if part == "entry" else args[1] == node)
            if selected and mode != "stable":
                reached.set()
                if not release.wait(20):
                    raise TimeoutError("Launch gate")
                if mode != "after-check":
                    check()
                dispatched.append(part)
            return launch(*args, **kwargs)

        server = FastMCP("synapse", instructions=SERVER_INSTRUCTIONS)
        register_tools(server, ToolProfile.DEFAULT, workspace=host)
        async with create_connected_server_and_client_session(server) as active:

            async def withheld() -> None:
                page = json.loads(await call(active, None, symbols=keys, mode="path"))
                assert page["status"] == "unavailable", page
                assert page["coverage"]["scope"] == "verified-backend-calls"
                assert not {"src", "nodes", "hops"}.intersection(page)
                assert "generation" not in page["coverage"]

            edits += 1
            text = f"{target}() + {edits}"
            save(source, body.replace(target + "()", text))
            await visible(active, keys[0], text)
            try:
                with patch.object(module, name, intercept), host.watch():
                    if mode == "stable":
                        first = await route(active, keys, [line], provider)
                        with patch.dict(os.environ, REPLAY_TOOL_DIRS=str(base / "replacement")):
                            assert await route(active, keys, [line], provider) == first
                            edits += 1
                            text = f"{target}() + {edits}"
                            save(source, body.replace(target + "()", text))
                            await visible(active, keys[0], text)
                            assert await route(active, keys, [line], provider) != first
                        tool.rename(saved)
                        await withheld()
                        await visible(active, keys[0], text)
                        saved.rename(tool)
                        await withheld()
                        print(
                            language, "unchanged and pinned OK, removal withdrawn, restart required"
                        )
                        return
                    try:
                        assert await asyncio.to_thread(reached.wait, 60), host.error
                        pending = host._pending
                        assert pending
                        await withheld()
                        # Keep a copy to restore without touching a real installation.
                        shutil.copy(victim, saved)
                        if mode == "after-check":
                            # Schedule the next monitor sweep after the child starts.
                            with host._lock:
                                check()
                                replacement.replace(victim)
                                release.set()
                                async with asyncio.timeout(10):
                                    while not trace.stat().st_size:
                                        await asyncio.sleep(0.01)
                        elif mode == "remove":
                            victim.unlink()
                        else:
                            replacement.replace(victim)
                    finally:
                        release.set()
                    await asyncio.to_thread(pending.result, 60)
                    await visible(active, keys[0], text)
                    runs = mode in ("entry-only", "after-check")
                    assert dispatched == ([part] if runs else []), (part, mode, dispatched)
                    marker = ("lsp" if is_rust else "load") if part == "entry" else part
                    calls = trace.read_text().splitlines()
                    assert calls == ([marker] if runs and part != "library" else []), (
                        part,
                        mode,
                        calls,
                    )
                    if mode == "entry-only" and part != "library":
                        assert not host.error, host.error
                        await route(active, keys, [line], provider)
                        status = "published"
                    else:
                        await withheld()
                        status = "withdrawn"
                        if mode == "entry-only":
                            assert host.error == "TypeScript exited with status 1", host.error
                    print(language, part, mode, "dispatch", len(dispatched), "trace", calls, status)
            finally:
                if saved.exists():
                    saved.replace(victim)
                replacement.unlink(missing_ok=True)

    try:
        async with session(python, root, None, False) as plain:
            ids = orient_handles(await call(plain, None, terms=[caller, target]))
            keys = [
                next(h for (name, _, _), h in ids.items() if name == n) for n in (caller, target)
            ]
            for mode in ("stable", "remove", "before-check", "after-check"):
                await trial("entry", mode)
            for part in files:
                if part != "entry":
                    for mode in ("entry-only", "before-check"):
                        await trial(part, mode)
            async with session(python, root, root, True, entry=ENTRY) as fresh:
                await route(fresh, keys, [line], provider)
                await visible(fresh, keys[0], f"{target}() + {edits}")
                print(language, "restored restart OK")
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


async def run(cache: Path, base: Path) -> None:
    node = shutil.which("node")
    assert node
    for language in ("typescript", "rust"):
        with patch.dict(os.environ, REPLAY_NODE=node):
            await exercise(cache, base / language, language)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
