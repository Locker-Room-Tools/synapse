"""Test nested Roslyn references against offline executions and fresh MSBuild inputs."""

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
from research.navigation.native29 import restore, route
from research.navigation.native36 import PROJECT
from research.navigation.native47 import ASSETS
from research.navigation.native51 import visible
from research.navigation.native65 import withheld
from research.navigation.native76 import APP, FILE, PROPS, captured_files, describe
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

LINK = '<ItemGroup><ProjectReference Include="../lib/Lib.csproj" /></ItemGroup>'
APP_XML = PROJECT.replace("</Project>", LINK + "</Project>")
LIB = "lib/Lib.csproj"
LIB_XML = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup><TargetFramework>net11.0</TargetFramework></PropertyGroup>
  <ItemGroup><Compile Remove="Extra.cs" /></ItemGroup>
  <Import Project="Choice.targets" Condition="Exists('Choice.targets')" />
</Project>"""
ENTRY = """class Entry {
    public static int Start() => Library.Pick(1);
    static void Main() => System.Console.WriteLine(Start());
}"""
WIDE = """public static partial class Library {
    public static int Pick(long value) => 22;
}"""
NARROW = WIDE.replace("long", "int").replace("22", "11")
ON = "<Project><PropertyGroup><Enabled>true</Enabled></PropertyGroup></Project>"
OPTION = """<Project><ItemGroup Condition="'$(Enabled)' == 'true'">
    <Compile Include="Extra.cs" />
</ItemGroup></Project>"""
BASE = "lib/Base.cs"
EXTRA = "lib/Extra.cs"
CHOICE = "lib/Choice.targets"


def fixture(root: Path, dotnet: Path) -> None:
    for name in ("app", "lib", "other"):
        (root / name).mkdir(parents=True)
    (root / PROPS).write_text(ON)
    (root / APP).write_text(APP_XML)
    (root / FILE).write_text(ENTRY)
    for folder in (root / "lib", root / "other"):
        (folder / "Lib.csproj").write_text(LIB_XML)
        (folder / "Base.cs").write_text(WIDE)
        (folder / "Extra.cs").write_text(NARROW)
    restore(root / "app", dotnet)
    restore(root / "other", dotnet)


def reference(root: Path, dotnet: Path, *, nested: bool = True) -> tuple[int, set[str]]:
    projects = (APP, LIB) if nested else ("App.csproj",)
    subprocess.run(
        [dotnet, "build", projects[0], "-t:Rebuild", "--no-restore", "-v:q"], cwd=root, check=True
    )
    value = subprocess.check_output(
        [dotnet, Path(projects[0]).parent / "bin/Debug/net11.0/App.dll"], cwd=root, text=True
    )
    sources: set[str] = set()
    for project in projects:
        raw = subprocess.check_output(
            [dotnet, "msbuild", project, "-getItem:Compile"], cwd=root, text=True
        )
        for item in json.loads(raw)["Items"]["Compile"]:
            sources.add(Path(item["FullPath"]).relative_to(root).as_posix())
    return int(value), sources


async def exercise(root: Path, control: Path, python: Path, dotnet: Path, helper: Path) -> None:
    originals = {
        p: p.read_bytes() for folder in (root, control) for p in folder.rglob("project.assets.json")
    }
    assert len(originals) == 6
    async with session(python, root, root, True) as client:

        async def handle(file: str, name: str) -> str:
            ids = orient_handles(await call(client, None, terms=[name], path_scope=file))
            return ids[name, file, 2]

        start = await handle(FILE, "Start")
        targets = {file: await handle(file, "Pick") for file in (BASE, EXTRA, "other/Base.cs")}
        assert len(set(targets.values())) == 3
        generations: set[str] = set()

        async def check(label: str, expected: int) -> tuple[set[str], set[str], dict[str, bytes]]:
            value, sources = reference(control, dotnet)
            assert value == expected, (label, value)
            selected = EXTRA if value == 11 else BASE
            pair = [start, targets[selected]]
            generation = await route(client, pair, [2])
            assert generation not in generations, label
            generations.add(generation)
            page = json.loads(await call(client, None, symbols=pair, mode="path", focus="source"))
            (hop,) = page["hops"]
            assert page["coverage"]["generation"] == generation
            assert hop["file"] == FILE and hop["column"] == ENTRY.splitlines()[1].index("Pick") + 1
            assert "Library.Pick(1)" in json.dumps(page["src"])
            await visible(client, targets[selected], f"=> {value};")
            for file, target in targets.items():
                if file != selected:
                    await withheld(
                        client,
                        [start, target],
                        generation,
                        outside=() if file in sources else ("end",),
                    )
            description = describe(root, helper)
            assert "gap" not in description, description
            docs = set(description["documents"])
            files = set(description["files"])
            captured = captured_files(root, python)
            assert {f for f in docs if "/obj/" not in f} == sources
            assert {p["name"]: p["links"] for p in description["projects"]} == {APP: [LIB], LIB: []}
            assert {APP, LIB, PROPS, "app/" + ASSETS, "lib/" + ASSETS} | docs <= files <= captured
            assert (CHOICE in files) == (root / CHOICE).exists()
            assert not any(f.startswith("other/") for f in files)
            assert {"other/Base.cs", "other/Extra.cs", "other/" + ASSETS, EXTRA} <= captured
            assert ("other/Choice.targets" in captured) == (root / "other/Choice.targets").exists()
            assert all(p.read_bytes() == body for p, body in originals.items())
            print(
                "verified",
                label,
                value,
                selected,
                "documents/files/captured",
                len(docs),
                len(files),
                len(captured),
            )

            return docs, files, {f: (root / f).read_bytes() for f in captured}

        docs, files, before_edit = await check("initial", 22)
        for name, body, expected in [
            ("other/Choice.targets", OPTION, 22),
            (CHOICE, OPTION, 11),
            (PROPS, ON.replace("true", "false"), 22),
            (PROPS, ON, 11),
            ("other/Choice.targets", None, 11),
            (CHOICE, None, 22),
            ("other/Base.cs", WIDE.replace("22", "33"), 22),
            (BASE, WIDE.replace("22", "33"), 33),
        ]:
            for folder in (control, root):
                if body is None:
                    (folder / name).unlink()
                else:
                    save(folder / name, body)
            print("previous membership", name, "document", name in docs, "input", name in files)
            docs, files, after_edit = await check(
                ("remove " if body is None else "save ") + name, expected
            )
            changed = {
                f
                for f in before_edit.keys() | after_edit.keys()
                if before_edit.get(f) != after_edit.get(f)
            }
            assert changed == {name}, changed
            before_edit = after_edit

        assets = root / "lib" / ASSETS
        for path, wrong, gap in [
            (assets, None, "FileNotFoundException"),
            (assets, originals[root / "other" / ASSETS], "incompatible restore assets"),
            (root / APP, PROJECT.encode(), "project references changed since restore"),
        ]:
            before = path.read_bytes()
            if wrong is None:
                path.unlink()
            else:
                path.write_bytes(wrong)
            await withheld(client, [start, targets[BASE]])
            assert describe(root, helper) == {"gap": gap}
            await visible(client, start, "Library.Pick(1)")
            await visible(client, targets[BASE], "=> 33;")
            await withheld(client, [start, targets[BASE]])
            assert (path.read_bytes() if path.exists() else None) == wrong
            path.write_bytes(before)
            await check("recovered " + gap, 33)
        print("distinct generations", len(generations))


async def run(base: Path, old: Path, python: Path) -> None:
    tool = shutil.which("dotnet")
    assert tool
    dotnet = Path(tool)
    root, control = base / "repo", base / "reference"
    data = base / "data"
    helper = data / "roslyn"
    shutil.copytree(old / "csharp/out/bin/RoslynProject/release", helper)
    os.environ.update(SYNAPSE_DATA_DIR=str(data), REPLAY_ENTRIES=json.dumps([APP]))
    fixture(root, dotnet)
    fixture(control, dotnet)
    try:
        await exercise(root, control, python, dotnet, helper / "RoslynProject.dll")
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(
            run(Path(tmp).resolve(), Path(sys.argv[1]).resolve(), Path(sys.argv[2]).absolute())
        )
