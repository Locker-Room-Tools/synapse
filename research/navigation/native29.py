"""Exercise the installed server on trusted, pre-restored C# projects over stdio."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from mcp import ClientSession

from research.navigation import native28
from research.navigation.native18 import CALLER, FACTORY, PROJECT, elapsed
from research.navigation.native22 import OFF, ON, OPTIONS
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import group_exists, save
from research.navigation.native26 import session
from research.navigation.native27 import unavailable
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_root, db_file_path


def restore(root: Path, dotnet: Path) -> None:
    subprocess.run(
        [dotnet, "restore", "--source", str(root), "-p:NuGetAudit=false"], cwd=root, check=True
    )


def fixture(root: Path, dotnet: Path) -> None:
    native28.fixture(root, dotnet)
    project = (
        (root / PROJECT)
        .read_text()
        .replace("../Library/", "Library/")
        .replace("<ProjectReference", '<Compile Remove="Library/**/*.cs" /><ProjectReference')
    )
    (root / "App.csproj").write_text(project)
    (root / PROJECT).unlink()
    shutil.rmtree(root / "App/obj")
    restore(root, dotnet)


def serilog(root: Path, dotnet: Path, checkout: Path) -> None:
    shutil.copytree(checkout / "src/Serilog", root)
    for name in ("Directory.Version.props", "Directory.Build.props"):
        shutil.copy(checkout / name, root / name)
    project = root / "Serilog.csproj"
    text = project.read_text().replace(
        "<TargetFrameworks>$(TargetFrameworks);net9.0;net8.0;net6.0;netstandard2.0</TargetFrameworks>",
        "<TargetFramework>net9.0</TargetFramework>",
    )
    project.write_text(
        "\n".join(
            line
            for line in text.splitlines()
            if not any(
                pattern in line
                for pattern in (
                    "<TargetFrameworks ",
                    "<IsTrimmable>",
                    'Include="Microsoft.SourceLink.GitHub"',
                    'Include="PolySharp"',
                )
            )
        )
    )
    restore(root, dotnet)


async def route(client: ClientSession, keys: list[str], lines: list[int]) -> str:
    async with asyncio.timeout(60):
        while True:
            path = json.loads(
                await call(client, None, symbols=[keys[0], keys[-1]], mode="path", focus="source")
            )
            if path["status"] not in ("unavailable", "stale"):
                break
            assert not {"src", "nodes", "hops"}.intersection(path)
            await asyncio.sleep(0.075)
    assert path["status"] == "found" and path["src"], path
    assert [n["h"] for n in path["nodes"]] == keys, path
    assert [h["line"] for h in path["hops"]] == lines, path
    assert all(h["res"] == "backend" for h in path["hops"])
    coverage = path["coverage"]
    assert coverage["scope"] == "verified-backend-calls" and coverage["provider"] == "Roslyn"
    return str(coverage["generation"])


async def exercise(python: Path, dotnet: Path, dll: Path, checkout: Path, base: Path) -> None:
    real = base / "serilog"
    serilog(real, dotnet, checkout)
    root = base / "fixture"
    fixture(root, dotnet)
    rules = root / "Library/Rules.targets"
    save(
        rules,
        rules.read_text().replace(
            "</Project>",
            """  <Import Project="../Auto.props" Condition="Exists('../Auto.props')" />
</Project>""",
        ),
    )
    helper = data_root() / "roslyn"
    assets = {path: path.read_bytes() for path in base.rglob("project.assets.json")}
    try:
        async with session(python, root, root, False):
            pass
        shutil.copytree(dll.parent, helper)
        other = root / "Other.csproj"
        other.touch()
        async with session(python, root, root, False):
            pass
        other.unlink()
        async with session(python, root, base, False):
            pass
        print("missing helper, ambiguous project and parent grant structural")
        assert not db_file_path(real).exists()
        async with session(python, real, real, True) as cold:
            terms = ["Tokenize", "ParsePropertyToken", "TrySplitTagContent"]
            data = orient_handles(await call(cold, None, terms=terms, path_scope="Parsing"))
            keys = [
                data[term, "Parsing/MessageTemplateParser.cs", line]
                for term, line in zip(terms, [48, 77, 167], strict=True)
            ]
            await route(cold, keys, [68, 96])
            print("cold Serilog Tokenize -> ParsePropertyToken -> TrySplitTagContent")
        async with session(python, root, None, False) as plain:
            terms = ["Main", "Run", "Leaf", "Virtual", "Unused", "Factory"]
            page = await call(plain, None, terms=terms)
            handles = orient_handles(page)
            main = handles["Main", CALLER, 2]
            targets = {
                line: h
                for (name, file, line), h in handles.items()
                if file == native28.SERVICE and name in ("Run", "Virtual", "Unused", "Leaf")
            }
            assert set(targets) == {1, 3, 4, 5, 6, 7, 8}, handles
            factory = handles["Factory", FACTORY, 1]
            pair = [main, targets[4]]
            chain = [main, targets[5], targets[6]]
            baseline = await call(plain, None, symbols=pair, mode="path")
            assert json.loads(baseline)["coverage"]["scope"] == "indexed-exact-scoped-calls"
            generations = set()
            async with session(python, root, root, True) as active:
                assert (await plain.list_tools()).tools == (await active.list_tools()).tools
                assert await call(active, None, terms=terms) == page

                async def check(concrete: bool) -> None:
                    generation = await route(active, chain, [6, 5])
                    assert generation not in generations
                    generations.add(generation)
                    for line in (1, 3, 4, 5, 7, 8):
                        keys = [main, targets[line]]
                        if line == 5 or (line == 4 and concrete):
                            assert await route(active, keys, [6 if line == 5 else 5]) == generation
                        else:
                            reply = json.loads(await call(active, None, symbols=keys, mode="path"))
                            assert (
                                reply["status"] == "not-found"
                                and reply["coverage"]["generation"] == generation
                            ), reply

                await check(False)
                print("default paths and exclusions verified")
                dep = root / FACTORY
                original = dep.read_text()
                edited = original.replace("IService Create", "Service Create")
                start = monotonic()
                save(dep, edited)
                await unavailable(active, pair)
                async with asyncio.timeout(10):
                    while True:
                        wire = json.loads(
                            await call(plain, None, symbols=[factory], focus="source")
                        )
                        if (
                            wire["symbols"]
                            and wire["symbols"][0].get("src", {}).get("text") == edited.rstrip()
                        ):
                            break
                        await asyncio.sleep(0.02)
                source = elapsed(start)
                await route(active, pair, [5])
                print("factory edit source and verified path ms", source, elapsed(start))
                await check(True)
                save(dep, original)
                await check(False)
                optional = root / "Auto.props"
                save(optional, ON)
                await check(True)
                optional.unlink()
                await check(False)
                print("optional import addition and removal verified")
                extra = root / "Library/Added.cs"
                save(
                    extra,
                    'public class Added { public int Forward() => new Service().Run("ok"); }\n',
                )
                await check(False)
                new = orient_handles(await call(active, None, terms=["Forward"]))
                assert (
                    await route(active, [new["Forward", "Library/Added.cs", 1], targets[5]], [1])
                    in generations
                )
                extra.unlink()
                await check(False)
                assert ("Forward", "Library/Added.cs", 1) not in orient_handles(
                    await call(active, None, terms=["Forward"])
                )
                print("source membership verified")
                props = root / OPTIONS
                save(props, ON)
                await check(True)
                props.unlink()
                for _ in range(25):
                    await unavailable(active, pair)
                    await asyncio.sleep(0.1)
                save(props, OFF)
                await check(False)
                print("failed import withdrawn and recovered", len(generations), "generations")
                restored = root / "Library/obj/project.assets.json"
                restored.unlink()
                for _ in range(25):
                    await unavailable(active, pair)
                    await asyncio.sleep(0.1)
                assert not restored.exists()
                restored.write_bytes(assets[restored])
                await check(False)
                print("missing dependency assets withheld without restore")
            assert await call(plain, None, symbols=pair, mode="path") == baseline
            marker = base / "pid"
            shim = base / "dotnet"
            shim.write_text("""#!/bin/sh
if [ "$2" = "--describe" ]; then
    echo "$$" > "$MARKER"
    exec /bin/sleep 120
fi
exec "$HOST" "$@"
""")
            shim.chmod(0o700)
            with patch.dict(
                os.environ,
                PATH=str(base) + os.pathsep + os.environ["PATH"],
                MARKER=str(marker),
                HOST=str(dotnet),
            ):
                async with session(python, root, root, True) as blocked:
                    async with asyncio.timeout(10):
                        while not marker.is_file() or not marker.read_text().strip():
                            await asyncio.sleep(0.03)
                    pid = int(marker.read_text())
                    assert group_exists(pid)
                    await unavailable(blocked, pair)
                    save(root / OPTIONS, ON)
                    async with asyncio.timeout(10):
                        while (value := marker.read_text().strip()) in ("", str(pid)):
                            await asyncio.sleep(0.03)
                    assert not group_exists(pid)
                    pid = int(value)
                    assert group_exists(pid)
                    assert await call(plain, None, symbols=pair, mode="path") == baseline
                assert not group_exists(pid)
            async with session(python, root, root, True) as fresh:
                assert await route(fresh, chain, [6, 5]) not in generations
                await route(fresh, pair, [5])
            assert await call(plain, None, symbols=pair, mode="path") == baseline
        assert assets and all(path.read_bytes() == raw for path, raw in assets.items())
        print("EOF cancelled worker, peer survived, restart verified, assets unchanged")
    finally:
        for folder in (root, real):
            request_watch_stop(folder)
            assert wait_for_watch_to_stop(folder)


async def run() -> None:
    python, dotnet, dll, checkout = [Path(arg).absolute() for arg in sys.argv[1:]]
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WATCH_EVENTS="1",
        ):
            async with asyncio.timeout(240):
                await exercise(python, dotnet, dll, checkout, base)


if __name__ == "__main__":
    asyncio.run(run())
