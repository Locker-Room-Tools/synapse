"""Compare TypeScript program membership with tsc and replay import edits over stdio."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from research.navigation import native51
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route
from research.navigation.native65 import withheld
from synapse.core.semantics import TypeScriptCalls
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.project import _inputs
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.watch.typescript import MAX_BYTES, Project, _discover

SWITCH = 'import type { Token } from "pkg"\nexport type Alias = Token\n'
ON = SWITCH + 'import "./extra"\n'
EXTRA = """import { blue } from "./leaf"
declare function h(tag: string, props: unknown, child: number): unknown
export function Extra() { return <div>{blue()}</div> }
"""
ROOTS = {"entry.ts", "switch.ts", "quiet.ts", "local.d.ts"}
CONFIG = {
    "compilerOptions": native51.CONFIG["compilerOptions"],
    "include": sorted(ROOTS),
    "exclude": ["view.tsx", "render.tsx", "extra.tsx"],
}
FILES = {
    **native51.FILES,
    "tsconfig.json": json.dumps(CONFIG),
    "package.json": '{"private":true}',
    "switch.ts": SWITCH,
    "extra.tsx": EXTRA,
    "quiet.ts": "export function Quiet() { return 7 }",
    "local.d.ts": "declare function Ambient(): number",
    "node_modules/pkg/package.json": '{"types":"index.d.ts"}',
    "node_modules/pkg/index.d.ts": "export type Token = string",
}


def compare(root: Path, query: TypeScriptCalls, large: bool, enabled: bool) -> None:
    def tsc(*args: str) -> str:
        return subprocess.check_output(
            [query.node, query.compiler.with_name("tsc.js"), *args], cwd=root, text=True, timeout=30
        )

    config = json.loads(tsc("--showConfig"))
    assert {name.removeprefix("./") for name in config["files"]} == ROOTS
    paths = {Path(p) for p in tsc("--noEmit", "--listFiles").splitlines()}
    external = {p for p in paths if not p.is_relative_to(root)}
    assert external and all(
        p.parent == query.compiler.parent and p.match("lib*.d.ts") for p in external
    )
    expected = ROOTS | {"view.tsx", "render.tsx", "leaf.ts", "node_modules/pkg/index.d.ts"}
    if enabled:
        expected.add("extra.tsx")
    assert {p.relative_to(root).as_posix() for p in paths - external} == expected
    project = Project.scan(root)
    assert project.exceeds_capture_limit() == large
    if large:
        sources, raw = _discover(query, project, Event())
    else:
        sources = _inputs(root, "tsconfig.json")
        raw = subprocess.check_output(
            [query.node, query.helper, query.compiler],
            input=query.request(root, {name: data.decode() for name, data in sources.items()}),
            timeout=30,
        )
    assert json.loads(raw)["programFiles"] == sorted(expected)
    assert expected <= sources.keys()
    assert "tsconfig.json" in sources and ("extra.tsx" in sources) == (enabled or not large)
    print(root.name, len(ROOTS), len(expected), len(external), sorted(sources.keys() - expected))


async def exercise(root: Path, python: Path, updated: bool) -> None:
    async with session(python, root, root, True) as client:
        terms = ["entry", "view", "render", "blue", "Extra", "Quiet"]
        ids = orient_handles(await call(client, None, terms=terms))
        handles = {name: key for (name, _, _), key in ids.items()}
        entry, view, render, blue, extra, quiet = (handles[name] for name in terms)
        generations = set()

        async def check(enabled: bool) -> None:
            current = await route(client, [entry, view, render, blue], [2, 2, 7], "TypeScript")
            assert current not in generations
            generations.add(current)
            await withheld(client, [quiet, blue], current)
            if enabled:
                assert await route(client, [extra, blue], [3], "TypeScript") == current
            else:
                for role, keys in (
                    ("start", [extra, blue]),
                    ("via", [entry, extra, blue]),
                    ("end", [entry, extra]),
                ):
                    await withheld(client, keys, current, outside=(role,) if updated else ())
            await native51.visible(client, extra, "blue()")

        await check(False)
        save(root / "switch.ts", ON)
        await check(True)
        save(root / "switch.ts", SWITCH + "missingName()")
        await withheld(client, [extra, blue])
        await native51.visible(client, extra, "blue()")
        save(root / "switch.ts", SWITCH)
        await check(False)
        print(root.name, "updated", updated, "generations", len(generations))


async def run(base: Path, build: Path) -> None:
    tools = base / "data/typescript"
    package = tools / "node_modules/typescript"
    shutil.copytree(build.parent / "cycle31/tools/node_modules/typescript", package)
    node = shutil.which("node")
    assert node
    helper = Path("backends/typescript/calls.cjs").resolve()
    query = TypeScriptCalls(Path(node).resolve(), helper, package / "lib/typescript.js")
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "data")):
        for large in (False, True):
            root = base / ("large" if large else "small")
            (root / "node_modules/pkg").mkdir(parents=True)
            for name, body in FILES.items():
                (root / name).write_text(body)
            if large:
                with (root / "node_modules/pad.bin").open("wb") as stream:
                    stream.truncate(MAX_BYTES + 1)
            for enabled in (True, False):
                save(root / "switch.ts", ON if enabled else SWITCH)
                await asyncio.to_thread(compare, root, query, large, enabled)
            for source in (build / "old.cjs", helper):
                shutil.copyfile(source, tools / "calls.cjs")
                try:
                    await exercise(root, build / "venv/bin/python", source == helper)
                finally:
                    request_watch_stop(root)
                    assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp).resolve(), Path(sys.argv[1]).resolve()))
