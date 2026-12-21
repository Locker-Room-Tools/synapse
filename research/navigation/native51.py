"""Exercise ordinary calls across TS and TSX with the installed stdio server."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp import ClientSession

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route, unavailable
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

VIEW = """import { blue, green } from "./leaf"
declare global { namespace JSX { interface IntrinsicElements { div: {} } } }
function h(tag: unknown, props: {value: number} | null, val?: number) { return props?.value ?? val }
function Card(props: {value: number, cb: () => void}) { throw Error("component") }
function callback() { throw Error("callback") }
function div() { throw Error("intrinsic") }
export function render() { return <div><Card cb={callback} value={/*🧭*/blue()} /></div> }
"""
FILES = {
    "entry.ts": 'import { view } from "./view"\nexport function entry() { return view() }',
    "view.tsx": 'import { render } from "./render"\nexport function view() { return render() }',
    "render.tsx": VIEW,
    "leaf.ts": "export function blue() { return 11 }\nexport function green() { return 22 }",
}
NAMES = ["entry", "view", "render", "blue", "green", "Card", "callback", "div"]
CONFIG = {
    "compilerOptions": {
        "strict": True,
        "jsx": "react",
        "jsxFactory": "h",
        "module": "commonjs",
        "target": "es2022",
        "types": [],
    },
    "files": list(FILES),
}


def reference(root: Path, compiler: Path, expected: int | None) -> None:
    with TemporaryDirectory() as out:
        result = subprocess.run(
            ["node", compiler, "-p", ".", "--outDir", out, "--listFiles", "--noEmitOnError"],
            cwd=root,
            text=True,
            capture_output=True,
            timeout=30,
        )
        assert {
            line.removeprefix(str(root) + "/")
            for line in result.stdout.splitlines()
            if line.startswith(str(root) + "/")
        } == set(FILES)
        if expected is None:
            assert result.returncode and "TS2304" in result.stdout, result.stdout[:500]
            return
        assert result.returncode == 0, result.stdout[:500]
        value = subprocess.check_output(
            ["node", "-p", "require('./entry.js').entry()"],
            cwd=out,
            text=True,
            timeout=10,
        )
        assert int(value) == expected


async def visible(client: ClientSession, handle: str, text: str) -> None:
    async with asyncio.timeout(10):
        while True:
            result = json.loads(await call(client, None, symbols=[handle], focus="source"))
            if any(text in item.get("src", {}).get("text", "") for item in result["symbols"]):
                return
            await asyncio.sleep(0.03)


async def exercise(root: Path, python: Path, tsc: Path, large: bool) -> None:
    root.mkdir()
    (root / "tsconfig.json").write_text(json.dumps(CONFIG))
    for name, body in FILES.items():
        (root / name).write_text(body)
    if large:
        (root / "ignored.tsx").write_text("//" + " " * (8 * 1024 * 1024))
    else:
        subprocess.run(
            [
                "node",
                Path(__file__).with_name("service51.cjs").resolve(),
                tsc.with_name("typescript.js"),
            ],
            cwd=root,
            check=True,
            timeout=30,
        )
    source = root / "render.tsx"
    reference(root, tsc, 11)
    async with (
        session(python, root, None, False) as plain,
        session(python, root, root, True) as active,
    ):
        page = await call(plain, None, terms=NAMES)
        assert page == await call(active, None, terms=NAMES)
        ids = orient_handles(page)
        handles = {name: key for (name, _, _), key in ids.items()}
        assert handles.keys() >= set(NAMES), ids
        chain = [handles[n] for n in NAMES[:3]]
        generations = set()

        async def check(target: str) -> None:
            keys = [*chain, handles[target]]
            generation = await route(active, keys, [2, 2, 7], "TypeScript")
            assert generation not in generations
            generations.add(generation)
            assert await route(active, chain[1:], [2], "TypeScript") == generation
            via = json.loads(
                await call(active, None, symbols=[keys[0], keys[2], keys[3]], mode="path")
            )
            assert via["status"] == "found" and via["coverage"]["generation"] == generation
            assert [node["h"] for node in via["nodes"]] == keys
            for name in ("green" if target == "blue" else "blue", "Card", "callback", "div"):
                miss = json.loads(
                    await call(active, None, symbols=[keys[2], handles[name]], mode="path")
                )
                assert (
                    miss["status"] == "not-found" and miss["coverage"]["generation"] == generation
                ), miss
            print(root.name, "verified", target, "TSX pair, via and four exclusions")

        await check("blue")
        previous = "blue"
        for new, value in [("green", 22), ("missing", None), ("blue", 11)]:
            save(source, VIEW.replace("blue()", new + "()"))
            pair = [chain[0], handles[previous]]
            await unavailable(active, pair)
            await visible(plain, chain[2], new + "()")
            reference(root, tsc, value)
            if value is None:
                await unavailable(active, pair)
                await visible(active, chain[2], new + "()")
                print(root.name, "invalid source visible, old path withdrawn")
            else:
                await check(new)
                previous = new


async def run(base: Path, cache: Path) -> None:
    tools = base / "data/typescript"
    package = tools / "node_modules/typescript"
    shutil.copytree(cache / "cycle31/tools/node_modules/typescript", package)
    shutil.copyfile("backends/typescript/calls.cjs", tools / "calls.cjs")
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "data")):
        for large in (False, True):
            root = base / ("large" if large else "small")
            try:
                await exercise(
                    root, cache / "cycle51/venv/bin/python", package / "lib/tsc.js", large
                )
            finally:
                request_watch_stop(root)
                assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp).resolve(), Path(sys.argv[1]).resolve()))
