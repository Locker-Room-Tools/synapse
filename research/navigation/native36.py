"""Replay explicit constructor selection against compiled calls and the installed server."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import unavailable
from research.navigation.native29 import restore, route
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

PROJECT = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net11.0</TargetFramework>
    <OutputType>Exe</OutputType>
    <NuGetAudit>false</NuGetAudit>
  </PropertyGroup>
</Project>"""
TYPES = """namespace Demo;
class Token
{
    public readonly int Marker;
    public Token(string s) { Marker = 11; }
    public Token(System.Uri u) => Marker = 22;
}
class Empty { }
class Primary(int x) { public int Value => x; }
"""
CALLER = """namespace Demo;
class Program
{
#line 900 "logical.cs"
    static Token Make() => /* 🧭 */ new Token(Choice.Value);
    static Token Known() => new Demo.Token("ok");
    static Token Short() => new("ok");
    static Empty Implicit() => new Empty();
    static Primary PrimaryUse() => new Primary(1);
    static Token Late(dynamic argument) => new Token(argument);
    static void Main() => System.Console.WriteLine(Make().Marker + " " + Known().Marker);
}
"""
STRING = 'namespace Demo; static class Choice { public static string Value => "ok"; }\n'
URI = STRING.replace('string Value => "ok"', "System.Uri Value => null")
BROKEN = (("null", "CS0121"), ("Unknown", "CS0103"))


def source(argument: str = "Choice.Value") -> bytes:
    return CALLER.replace("Choice.Value", argument).replace("\n", "\r\n").encode("utf-8-sig")


def fixture(root: Path, dotnet: Path) -> None:
    root.mkdir()
    (root / "App.csproj").write_text(PROJECT)
    (root / "Types.cs").write_text(TYPES)
    (root / "Program.cs").write_bytes(source())
    (root / "Choice.cs").write_text(STRING)
    restore(root, dotnet)


def compiled(root: Path, dotnet: Path) -> None:
    fixture(root, dotnet)
    command = [str(dotnet), "build", "--no-restore", "--no-incremental", "-v:q"]
    for text, expected in ((STRING, "11 11"), (URI, "22 11")):
        (root / "Choice.cs").write_text(text)
        subprocess.run(command, cwd=root, check=True)
        result = subprocess.check_output([dotnet, root / "bin/Debug/net11.0/App.dll"], text=True)
        assert result.strip() == expected, result
        print("compiled", expected)
    for argument, code in BROKEN:
        (root / "Program.cs").write_bytes(source(argument))
        bad = subprocess.run(command, cwd=root, capture_output=True, text=True)
        assert bad.returncode and code in bad.stdout, bad.stdout
        print("rejected", code)


async def exercise(root: Path, python: Path) -> None:
    async with (
        session(python, root, None, False) as plain,
        session(python, root, root, True) as active,
    ):
        ids = orient_handles(
            await call(plain, None, terms=["Token", "Primary", "Empty"], path_scope="Types.cs")
        )
        ids.update(
            orient_handles(
                await call(
                    plain, None, terms=["Make", "Known", "Short", "Implicit", "PrimaryUse", "Late"]
                )
            )
        )
        cls, text, uri = (ids["Token", "Types.cs", line] for line in (2, 5, 6))
        assert len({cls, text, uri}) == 3
        make, known, short, implicit, primary, late = (
            ids[name, "Program.cs", line]
            for line, name in enumerate(
                ("Make", "Known", "Short", "Implicit", "PrimaryUse", "Late"), 5
            )
        )
        pair = [make, text]
        baseline = await call(plain, None, symbols=[make, cls], mode="path")
        assert json.loads(baseline)["coverage"]["scope"] == "indexed-exact-scoped-calls"
        seen = set()

        async def check(selected: str) -> None:
            generation = await route(active, [make, selected], [5])
            assert generation not in seen
            seen.add(generation)
            for caller, target, line, col in ((make, selected, 5, 43), (known, text, 6, 38)):
                reply = json.loads(await call(active, None, symbols=[caller, target], mode="path"))
                assert reply["coverage"]["generation"] == generation
                assert [n["h"] for n in reply["nodes"]] == [caller, target]
                (hop,) = reply["hops"]
                assert (hop["file"], hop["line"], hop["column"], hop["use"], hop["res"]) == (
                    "Program.cs",
                    line,
                    col,
                    "object-creation",
                    "backend",
                ), hop
            negatives = [
                (make, cls),
                (make, uri if selected == text else text),
                (known, cls),
                (known, uri),
                (implicit, ids["Empty", "Types.cs", 8]),
                (primary, ids["Primary", "Types.cs", 9]),
            ]
            negatives.extend(
                (caller, target) for caller in (short, late) for target in (cls, text, uri)
            )
            for a, b in negatives:
                reply = json.loads(await call(active, None, symbols=[a, b], mode="path"))
                assert (
                    reply["status"] == "not-found" and reply["coverage"]["generation"] == generation
                ), reply
            assert await call(plain, None, symbols=[make, cls], mode="path") == baseline
            print(
                "verified",
                len(seen),
                "selected",
                5 if selected == text else 6,
                "exclusions",
                len(negatives),
            )

        await check(text)
        save(root / "Choice.cs", URI)
        await unavailable(active, pair)
        assert (root / "Program.cs").read_bytes() == source()
        await check(uri)
        for argument, code in BROKEN:
            save(root / "Program.cs", source(argument).decode())
            for _ in range(25):
                await unavailable(active, [make, uri])
                await asyncio.sleep(0.1)
            page = json.loads(await call(plain, None, symbols=[make], focus="source"))
            assert f"new Token({argument})" in page["symbols"][0]["src"]["text"]
            print("withdrawn", code, "structural source current")
            save(root / "Program.cs", source().decode())
            await check(uri)
        save(root / "Choice.cs", STRING)
        await check(text)


async def run(base: Path, build: Path) -> None:
    tool = shutil.which("dotnet")
    assert tool
    dotnet = Path(tool)
    compiled(base / "compiled", dotnet)
    root = base / "live"
    fixture(root, dotnet)
    shutil.copytree(build / "csharp/out/bin/RoslynProject/release", base / "data/roslyn")
    with patch.dict(
        os.environ,
        SYNAPSE_DATA_DIR=str(base / "data"),
        SYNAPSE_SHARED_WATCH="1",
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_WATCH_EVENTS="1",
    ):
        try:
            await exercise(root, build / "venv/bin/python")
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp).resolve(), Path(sys.argv[1]).resolve()))
