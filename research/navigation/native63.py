"""Replay isolated family installations through a research launcher or installed CLI."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation import native34
from research.navigation.host60 import activate, inventory, selected
from research.navigation.host63 import BUILD_HOST, ENTRIES
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native29 import restore
from research.navigation.native51 import visible
from research.navigation.native60 import verify_path
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

ENTRY: Path | None = Path(__file__).with_name("host63.py").resolve()
PROVIDERS = {"go": "go/packages", "csharp": "Roslyn", "python": "Pyright"}
MISSING = {
    "go": "synapse-go",
    "csharp": BUILD_HOST,
    "python": "dist/pyright-langserver.js",
}


def fixture(root: Path) -> Path:
    root.mkdir(parents=True)
    if root.name == "go":
        (root / "go.mod").write_text("module example.local/test\n\ngo 1.23\n")
        source = root / "probe.go"
        source.write_text(
            "package probe\nfunc Leaf() int { return 11 }\nfunc Start() int { return Leaf() + 0 }\n"
        )
    elif root.name == "csharp":
        (root / "Probe.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            "<TargetFramework>net11.0</TargetFramework></PropertyGroup></Project>"
        )
        source = root / "Probe.cs"
        source.write_text(
            "public class Probe {\n public static int Leaf() => 11;\n"
            " public static int Start() => Leaf() + 0;\n}\n"
        )
        dotnet = shutil.which("dotnet")
        assert dotnet
        restore(root, Path(dotnet))
    else:
        version = f"{sys.version_info.major}.{sys.version_info.minor}"
        (root / "pyrightconfig.json").write_text(json.dumps(dict(pythonVersion=version)))
        source = root / "probe.py"
        source.write_text("def Leaf() -> int: return 11\n\ndef Start() -> int: return Leaf() + 0\n")
    return source


async def stage(python: Path, root: Path, data: Path) -> None:
    family = root.name
    store = data / "managed" / family
    first, second = store / "v1", store / "v2"
    if family == "go":
        first.mkdir(parents=True)
        shutil.copy(data / "bin/synapse-go", first)
    else:
        shutil.copytree(data / ("roslyn" if family == "csharp" else "pyright"), first)
    for path in first.rglob("*"):
        if path.is_file():
            path.chmod(path.stat().st_mode & ~0o222)
    files = inventory(first)
    assert activate(first, files)
    shutil.copytree(first, second)
    missing = second / MISSING[family]
    missing.unlink()
    assert not activate(second, files) and selected(store) == first
    # Deliberately bypass inventory validation in a disposable copy to test startup alone.
    save(store / "active", "v2")
    print(family, len(files), "files, incomplete activation rejected")
    if "--raw" in sys.argv and ENTRY is not None:
        result = subprocess.check_output(
            [python, "-I", ENTRY, "check", root],
            env=dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root)),
            text=True,
            timeout=60,
        )
        print(family, "without extra preflight", result.strip())
    async with probe(python, root, "incomplete", None):
        pass
    missing.symlink_to(first / MISSING[family])
    async with probe(python, root, "linked", None):
        pass
    missing.unlink()
    assert activate(first, files)
    shutil.copy(first / MISSING[family], missing)
    assert inventory(second) == files


def launched(log: Path, slot: Path, family: str, initial: bool, scratch: Path) -> None:
    if family == "typescript":
        slot = slot / "typescript"
    records = [json.loads(row) for row in log.read_text().splitlines()]
    log.write_text("")
    commands = set()
    temporary = []
    for cwd, *args in records:
        if cwd == "temp":
            path = Path(args[0]).resolve()
            assert path.is_relative_to(scratch), path
            temporary.append(path)
            continue
        assert Path(cwd) == slot, (cwd, args)
        if family != "go":
            tool = shutil.which("dotnet" if family == "csharp" else "node")
            assert tool and args.pop(0) == str(Path(tool).resolve())
        commands.add(tuple(args))
    helper = str(slot / ENTRIES[family])
    expected: set[tuple[str, ...]]
    if family == "typescript":
        compiler = str(slot / "lib/typescript.js")
        expected = {(helper, compiler)}
        if initial:
            expected.add((helper, compiler, "--info"))
    elif family == "python":
        assert temporary and all(not path.exists() for path in temporary)
        expected = {(helper, "--stdio")}
        if initial:
            expected.add((str(slot / "index.js"), "--version"))
    else:
        expected = {(helper, "--describe"), (helper,) if family == "go" else (helper, "--calls")}
        if initial:
            expected.add((helper, "--info"))
    assert commands == expected, (commands, expected)


@asynccontextmanager
async def probe(
    python: Path, root: Path, label: str, slot: Path | None, *, trusted: bool = True
) -> AsyncIterator[Callable[[int], Awaitable[None]]]:
    family = root.name
    if family == "typescript":
        terms, line, provider = ["render", "blue"], 7, "TypeScript"
    else:
        terms, line, provider = ["Start", "Leaf"], 3, PROVIDERS[family]
    log = root.parent / f"{family}-{label}.jsonl"
    log.touch()
    grant = root if trusted else None
    with (
        TemporaryDirectory(dir="/tmp") as tmp,
        patch.dict(os.environ, REPLAY_LOG=str(log), TMPDIR=tmp, GOTMPDIR=tmp),
    ):
        async with session(python, root, grant, slot is not None, entry=ENTRY) as client:
            ids = orient_handles(await call(client, None, terms=terms))
            keys = [next(h for (n, _, _), h in ids.items() if name == n) for name in terms]
            if family == "csharp" and (root / "Engine.cs").exists():
                assert keys == [ids["Start", "Probe.cs", 3], ids["Leaf", "Engine.cs", 1]]
            previous = ""

            async def check(n: int) -> None:
                nonlocal previous
                text = f"{terms[1]}() + {n}"
                if slot is None:
                    await visible(client, keys[0], text)
                    if not trusted:
                        result = json.loads(await call(client, None, symbols=keys, mode="path"))
                        assert result["coverage"]["scope"] == "indexed-exact-scoped-calls"
                    assert not any(
                        json.loads(row)[0] != "temp" for row in log.read_text().splitlines()
                    )
                else:
                    generation = await verify_path(client, keys, line, provider, text)
                    assert generation != previous
                    if ENTRY is not None:
                        launched(log, slot, family, not previous, Path(tmp).resolve())
                    previous = generation
                print(family, label, slot.name if slot else "structural", text, previous)

            if slot is None:
                await check(0)
            yield check


async def run(cache: Path, base: Path, python: Path, helper: Path) -> None:
    data = base / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    native34.prepare(cache, base, data, helper)
    sources = {f: fixture(base / "live" / f) for f in PROVIDERS}
    original = {f: path.read_text() for f, path in sources.items()}
    stores = {f: data / "managed" / f for f in PROVIDERS}
    roots = [source.parent for source in sources.values()]
    before = {f: inventory(p.parent) for f, p in sources.items()}
    locked = []
    try:
        for root in roots:
            await stage(python, root, data)
            async with probe(python, root, "no-grant", None, trusted=False):
                pass
        expected = {f: inventory(s / "v1") for f, s in stores.items()}
        for s in stores.values():
            for slot in (s / "v1", s / "v2"):
                for path in (slot, *slot.rglob("*")):
                    if path.is_dir():
                        path.chmod(0o500)
                        locked.append(path)
                    assert not os.access(path, os.W_OK)
        async with AsyncExitStack() as stack:
            active = []
            for label in ("v1", "v2"):
                for f, store in stores.items():
                    peers = {s: selected(s) for s in stores.values() if s != store}
                    assert activate(store / label, expected[f])
                    assert all(selected(s) == path for s, path in peers.items())
                    check = await stack.enter_async_context(
                        probe(python, sources[f].parent, label, store / label)
                    )
                    await check(0)
                    active.append(check)
            for n in (1, 2):
                if n == 2:
                    for f, store in stores.items():
                        assert activate(store / "v1", expected[f])
                        async with probe(
                            python, sources[f].parent, "rollback", store / "v1"
                        ) as restarted:
                            await restarted(1)
                for f, path in sources.items():
                    save(path, original[f].replace("+ 0", f"+ {n}"))
                await asyncio.gather(*(check(n) for check in active))
        for f, path in sources.items():
            current = inventory(path.parent)
            changes = [
                str(p) for p in set(current) | set(before[f]) if current.get(p) != before[f].get(p)
            ]
            print(f, "changed", sorted(changes))
            assert path.name in changes
            for name in set(changes) - {path.name}:
                assert f == "csharp" and name.startswith("obj/Debug/net11.0/"), name
        # In the installed replay, leave no fixed tools to mask a selection error.
        parity_stores = stores.copy()
        if ENTRY is None:
            rust = data / "managed/rust/v1"
            ts = data / "managed/typescript/v1"
            rust.mkdir(parents=True)
            ts.mkdir(parents=True)
            (data / "bin/rust-analyzer").rename(rust / "rust-analyzer")
            (data / "scip").rename(rust / "scip")
            (data / "typescript/node_modules/typescript").rename(ts / "typescript")
            (data / "typescript/calls.cjs").rename(ts / "typescript/calls.cjs")
            for name in ("bin", "roslyn", "pyright"):
                (data / name).rename(base / f"fixed-{name}")
            for store in (rust.parent, ts.parent):
                parity_stores[store.name] = store
                expected[store.name] = inventory(store / "v1")
        rows = (cache / "cycle62/control34.log").read_text().splitlines()
        for f in (*stores, "rust", "typescript"):
            for other, store in parity_stores.items():
                if f == other:
                    assert activate(store / "v1", expected[f])
                else:
                    save(store / "active", "invalid")
            root = base / f
            roots.append(root)
            cases = [c for c in native34.labels() if c.language == f]
            for case in cases:
                native34.validate(root, case)
            entry = ENTRY if f in stores else None
            scores = await native34.paths(python, root, cases, True, {}, entry=entry)
            fixed = [row.split("\t") for row in rows if row.startswith(f"case\t{f}\t")]
            assert [row[2:5] for row in fixed] == [[c.kind, c.caller, c.target] for c in cases]
            baseline = [row[6] for row in fixed]
            assert scores == baseline, (f, scores, baseline)
            print(f, "parity", len(scores), "hits", scores.count("hit"))
        for f, store in stores.items():
            assert inventory(store / "v1") == inventory(store / "v2") == expected[f]
    finally:
        for folder in locked:
            folder.chmod(0o700)
        for root in roots:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    if "--installed" in sys.argv:
        ENTRY = None
    with TemporaryDirectory() as tmp:
        asyncio.run(
            run(
                Path(sys.argv[1]).resolve(),
                Path(tmp).resolve(),
                Path(sys.argv[2]).absolute(),
                Path(sys.argv[3]).resolve(),
            )
        )
