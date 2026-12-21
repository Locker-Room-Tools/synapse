"""Compare static TypeScript member choices with execution and installed path admission."""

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

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route, unavailable
from research.navigation.native31 import codec
from research.navigation.native34 import labels, validate
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

PROBE = Path(__file__).with_name("members37.cjs").resolve()
CASES = [c for c in labels() if c.language == "typescript" and c.kind == "member"]
SITES = {f"{c.caller.split(':')[0]}:{site}": c for c in CASES for site in c.sites.split()}
CONTROLS = """export class Reader { read() { return 1; } }
export class Child extends Reader { override read() { return 2; } }
export class Other { read() { return 3; } }
interface Port { read(): number }
export function local() { const r = new Reader(); return r.read(); }
export function typed(r: Reader) { return r.read(); }
export function viaPort(r: Port) { return r.read(); }
export function union(r: Reader | Other) { return r.read(); }
export function value() { const r = new Reader(); return r.read; }
export function edited() { const r = new Reader(); r.read = () => 4; return r.read(); }
export function fresh() { return new Reader().read(); }
"""
RUN = """const codec = require("./sourcemap-codec.js");
console.log(codec.encode([[[0],[1]],[[2]]]), JSON.stringify(codec.decode("AAAA")));"""


def choices(root: Path, lib: Path, *args: str) -> dict[str, Any]:
    raw = subprocess.check_output(["node", PROBE, lib / "typescript.js", *args], cwd=root)
    result = json.loads(raw)
    assert isinstance(result, dict)
    return result


def controls(root: Path, lib: Path) -> None:
    root.mkdir()
    (root / "tsconfig.json").write_text(
        '{"compilerOptions":{"module":"NodeNext","strict":true,"types":[]}}'
    )
    (root / "controls.ts").write_text(CONTROLS)
    rows = choices(root, lib)
    calls = {int(k.split(":")[1]): v for k, v in rows.items()}
    assert set(calls) == {5, 6, 7, 8, 10, 11}  # Line 9 takes a method as a value.
    for line, row in calls.items():
        assert row["selected"] == ("controls.ts:4:18" if line == 7 else "controls.ts:1:23")
    assert len(calls[8]["implementations"]) == 3
    subprocess.run(["node", lib / "tsc.js", "-p", "."], cwd=root, check=True)
    command = """const c = require("./controls.js");
const values = [c.local(), c.typed(new c.Reader()), c.typed(new c.Child()),
    c.typed({read:()=>5}), c.viaPort(new c.Child()), c.union(new c.Other()),
    typeof c.value(), c.edited(), c.fresh()];
console.log(JSON.stringify(values));"""
    values = json.loads(subprocess.check_output(["node", "-e", command], cwd=root))
    assert values == [1, 1, 2, 5, 2, 3, "function", 4, 1], values
    print("dispatch controls", values)


def trace(line: int) -> str:
    return f' console.log({line}, new Error().stack!.split("\\n")[2]);'


def replace_methods(text: str, log: str = "") -> str:
    lines = text.splitlines(keepends=True)
    for line, edit in (
        (
            16,
            "Object.assign(reader, {next: () => {TRACE reader.pos++; return 67;}, "
            "peek: () => {TRACE return 65;}});",
        ),
        (
            35,
            "Object.assign(builder, {write: () => {TRACE}, "
            'flush: () => {TRACE return "patched";}});',
        ),
    ):
        assert lines[line - 1].endswith("{\n")
        lines[line - 1] = lines[line - 1][:-1] + " " + edit.replace("TRACE", log) + "\n"
    return "".join(lines)


def replay(root: Path, lib: Path, original: str) -> None:
    # Instrument a separate execution copy after checking the unmodified declarations.
    assert len(CASES) == 5 and len(SITES) == 6
    out = root.parent / "js"
    strings = root / "src/strings.ts"
    vlq = root / "src/vlq.ts"
    methods = strings.read_text()
    expected: dict[str, object] = {}
    for edited in (False, True):
        strings.write_text(methods)
        vlq.write_text(replace_methods(original) if edited else original)
        for case in CASES:
            validate(root, case)
        for args in ((), ("--emit-mode",)):
            rows = choices(root, lib, *args)
            for site, case in SITES.items():
                row = rows[site]
                file, line, name = case.target.split(":")
                target = f"{file}:{line}:3"
                assert row["name"] == name and row["selected"] == target
                assert row["implementations"] == [target]
                assert row["owner"] == case.caller.rsplit(":", 1)[0] + ":17"
                assert row["receiver"] == (
                    "Parameter" if site.startswith("vlq.ts") else "VariableDeclaration"
                )
                assert expected.setdefault(site, row) == row
        for instrumented in (False, True):
            if instrumented:
                lines = methods.splitlines()
                for start in (29, 38, 52, 56):
                    lines[start - 1] += trace(start)
                strings.write_text("\n".join(lines) + "\n")
                if edited:
                    vlq.write_text(replace_methods(original, trace(0)))
            subprocess.run(
                [
                    "node",
                    lib / "tsc.js",
                    "-p",
                    ".",
                    "--module",
                    "NodeNext",
                    "--rootDir",
                    "src",
                    "--outDir",
                    out,
                    "--sourceMap",
                ],
                cwd=root,
                check=True,
            )
            result = subprocess.check_output(
                ["node", "--enable-source-maps", "-e", RUN], cwd=out, text=True
            ).splitlines()
            output = result.pop()
            assert output == ("patched [[[1,1,1,1]]]" if edited else "A,C;E [[[0,0,0,0]]]"), output
            frames = {(r.rsplit("/", 1)[1].rstrip(")"), int(r.split()[0])) for r in result}
            if instrumented:
                assert frames == {
                    (site, 0 if edited else int(c.target.split(":")[1]))
                    for site, c in SITES.items()
                }, frames
                print("replacement" if edited else "original", output, len(frames), "sites")


async def installed(root: Path, python: Path, original: str, broken: str) -> None:
    (root / "src/namespace.ts").write_text(
        'import * as vlq from "./vlq";\n'
        "export function signed(n: number) { return vlq.encodeSign(n); }\n"
    )
    vlq = root / "src/vlq.ts"
    async with (
        session(python, root, None, False) as plain,
        session(python, root, root, True) as active,
    ):
        keys = {}
        for anchor in dict.fromkeys(a for c in CASES for a in (c.caller, c.target)):
            file, line, name = anchor.split(":")
            file = "src/" + file
            page = await call(plain, None, terms=[name], path_scope=file)
            keys[anchor] = orient_handles(page)[name, file, int(line)]
        direct = [keys["sourcemap-codec.ts:91:encode"], keys["vlq.ts:35:encodeInteger"]]
        ns = orient_handles(await call(plain, None, terms=["signed", "encodeSign"]))
        namespace = [ns["signed", "src/namespace.ts", 2], ns["encodeSign", "src/vlq.ts", 44]]
        generations = set()

        async def check() -> None:
            current = await route(active, direct, [109], "TypeScript")
            assert current not in generations
            generations.add(current)
            assert await route(active, namespace, [2], "TypeScript") == current
            for case in CASES:
                pair = [keys[case.caller], keys[case.target]]
                page = json.loads(await call(active, None, symbols=pair, mode="path"))
                assert (
                    page["status"] == "not-found" and page["coverage"]["generation"] == current
                ), page

        await check()
        save(vlq, replace_methods(original))
        await unavailable(active, direct)
        await check()
        save(vlq, broken)
        for _ in range(15):
            await unavailable(active, direct)
            await asyncio.sleep(0.1)
        source = json.loads(await call(plain, None, symbols=[direct[1]], focus="source"))
        assert 'builder.write("invalid")' in source["symbols"][0]["src"]["text"]
        save(vlq, original)
        await check()
        print(
            "installed direct and namespace calls, five exclusions, failure, peer and recovery",
            len(generations),
        )


async def run(base: Path, cache: Path, python: Path) -> None:
    modules = cache / "cycle31/tools/node_modules"
    compiler = modules / "typescript"
    node = shutil.which("node")
    assert node
    controls(base / "controls", compiler / "lib")
    root = base / "live"
    codec(root, modules / "@jridgewell/sourcemap-codec", compiler, Path(node))
    original = (root / "src/vlq.ts").read_text()
    runtime = shutil.copytree(root, base / "runtime")
    broken = original.replace("builder.write(intToChar[clamped])", 'builder.write("invalid")')
    (runtime / "src/vlq.ts").write_text(broken)
    bad = subprocess.run(
        [node, compiler / "lib/tsc.js", "-p", runtime, "--noEmit"], capture_output=True, text=True
    )
    assert bad.returncode and "TS2345" in bad.stdout, bad.stdout
    replay(runtime, compiler / "lib", original)
    tools = base / "data/typescript"
    shutil.copytree(compiler, tools / "node_modules/typescript")
    shutil.copy(Path("backends/typescript/calls.cjs"), tools)
    with patch.dict(
        os.environ,
        SYNAPSE_DATA_DIR=str(base / "data"),
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_SHARED_WATCH="1",
        SYNAPSE_WATCH_EVENTS="1",
    ):
        try:
            await installed(root, python, original, broken)
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        cache = Path(sys.argv[1]).resolve()
        python = (
            Path(sys.argv[2]).absolute() if len(sys.argv) > 2 else cache / "cycle36/venv/bin/python"
        )
        asyncio.run(run(Path(tmp).resolve(), cache, python))
