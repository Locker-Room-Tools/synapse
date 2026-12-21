"""Check Roslyn document membership against MSBuild and installed path responses."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native29 import restore, route, serilog
from research.navigation.native34 import labels, paths, validate
from research.navigation.native51 import visible
from research.navigation.native65 import withheld
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

APP = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup><TargetFramework>net11.0</TargetFramework></PropertyGroup>
  <Import Project="Metadata.cs" />
  <ItemGroup>
    <Compile Remove="Lib/**/*.cs;Metadata.cs;Removed.cs" />
    <ProjectReference Include="Lib/Lib.csproj" />
  </ItemGroup>
</Project>
"""
FILES = {
    "App.csproj": APP,
    "Metadata.cs": "<Project><PropertyGroup><Flag>1</Flag></PropertyGroup></Project>",
    "Entry.cs": """public class Entry {
    public static int Start() => Library.Leaf();
#if NEVER
    public static int Inactive() => Library.Leaf();
#endif
}
""",
    "Removed.cs": """class Extra {
    static int Hidden() => Library.Leaf();
}
""",
    "Quiet.cs": "class Quiet { static int Silent() => 5; }",
    "Lib/Lib.csproj": '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
    "<TargetFramework>net11.0</TargetFramework></PropertyGroup></Project>",
    "Lib/Library.cs": "public class Library { public static int Leaf() => 7; }",
}

ON = APP.replace(";Removed.cs", "")
PROJECT = "App.csproj"


def compare(root: Path, helper: Path, included: bool) -> None:
    build = dict(project=PROJECT, framework="net11.0", configuration="Debug")
    raw = subprocess.check_output(
        ["dotnet", helper / "RoslynProject.dll", "--describe"],
        input=json.dumps(dict(root=str(root), managed=True, build=build)),
        text=True,
    )
    description = json.loads(raw)
    compiled: set[str] = set()
    for project in (PROJECT, "Lib/Lib.csproj"):
        items = subprocess.check_output(
            [
                "dotnet",
                "msbuild",
                project,
                "-t:Compile",
                "-getItem:Compile",
                "-p:DesignTimeBuild=true",
                "-p:SkipCompilerExecution=true",
                "-p:BuildProjectReferences=false",
                "-p:ProvideCommandLineArgs=true",
            ],
            cwd=root,
            text=True,
        )
        for item in json.loads(items)["Items"]["Compile"]:
            compiled.add(Path(item["FullPath"]).relative_to(root).as_posix())
    assert {"Entry.cs", "Lib/Library.cs", "Quiet.cs"} <= compiled
    assert ("Removed.cs" in compiled) == included
    assert "Metadata.cs" in description["files"] and "Metadata.cs" not in compiled
    assert description["documents"] == sorted(compiled), (description, compiled)
    print("MSBuild and Roslyn", len(compiled), "documents in", len(description["files"]), "inputs")


async def exercise(root: Path, python: Path, updated: bool) -> None:
    async with session(python, root, root, True) as client:
        names = ["Start", "Leaf", "Silent", "Inactive", "Hidden"]
        ids = orient_handles(await call(client, None, terms=names))
        start, leaf, quiet, inactive, hidden = (
            next(h for (symbol, _, _), h in ids.items() if symbol == name) for name in names
        )
        generations = set()
        for state in range(3 if updated else 1):
            if state:
                save(root / PROJECT, ON if state == 1 else APP)
                await withheld(client, [hidden, leaf])
            generation = await route(client, [start, leaf], [2])
            assert generation not in generations
            generations.add(generation)
            await withheld(client, [quiet, leaf], generation)
            await withheld(client, [inactive, leaf], generation)
            await visible(client, hidden, "Library.Leaf()")
            if state == 1:
                assert await route(client, [hidden, leaf], [2]) == generation
            else:
                for keys, role in (
                    ([hidden, leaf], "start"),
                    ([start, hidden, leaf], "via"),
                    ([start, hidden], "end"),
                ):
                    await withheld(client, keys, generation, outside=(role,) if updated else ())
            assert all(
                (root / name).read_text() == body
                for name, body in FILES.items()
                if name.endswith(".cs")
            )
            print("updated helper", updated, "state", state, "verified")


async def run(build: Path, old: Path, base: Path) -> None:
    root = base / "live"
    (root / "Lib").mkdir(parents=True)
    for name, text in FILES.items():
        (root / name).write_text(text)
    dotnet = Path("dotnet")
    restore(root, dotnet)
    helper = build / "csharp/out/bin/RoslynProject/release"
    for included in (True, False):
        save(root / PROJECT, ON if included else APP)
        compare(root, helper, included)

    data = base / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    store = data / "managed/csharp"
    python = build / "venv/bin/python"
    try:
        for slot, location in (("v1", old), ("v2", helper)):
            shutil.copytree(location, store / slot)
            save(store / "active", slot)
            await exercise(root, python, slot == "v2")
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)

    real = base / "serilog"
    serilog(real, dotnet, build.parent / "cycle05/roots/serilog-4.2.0")
    cases = [case for case in labels() if case.language == "csharp"]
    for case in cases:
        validate(real, case)
    try:
        save(store / "active", "v1")
        baseline = await paths(python, real, cases, True, {})
        assert baseline.count("hit") == 14 and baseline.count("miss") == 2
        save(store / "active", "v2")
        assert await paths(python, real, cases, True, {}) == baseline
        print(len(cases), "unchanged Serilog outcomes")
    finally:
        request_watch_stop(real)
        assert wait_for_watch_to_stop(real)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(
            run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp).resolve())
        )
