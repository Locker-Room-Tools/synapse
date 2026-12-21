"""Compare a real linked C# Compile item with an in-project copy on an installed wheel."""

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession
from tree_sitter_language_pack import cache_dir

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.native93 import call, cli
from research.navigation.native94 import edited, inventory, matches_in, session

PROJECT = "RoslynProject.csproj"
DIR = Path("backends/roslyn-project")
LINK = '    <Compile Include="../roslyn/PointFact.cs" Link="PointFact.cs" />\n'
ORIGINAL = "FindToken(position)"
EDIT = "FindToken(position, findInsideTrivia: true)"
PROBE = """using Microsoft.CodeAnalysis;
internal static class Probe {
    internal static int Leaf() => 5;
    internal static int Local() => Leaf();
    internal static IEnumerable<PointFact> ReadPoint(Compilation c, SyntaxTree t) =>
        PointFact.Query(c, t, 0);
}
"""
EXCLUDED = "internal class Excluded { internal static int Hidden() => Probe.Leaf(); }\n"


def configure(project: Path, local: bool, *, probe: bool) -> Path:
    manifest = project / PROJECT
    xml = manifest.read_text()
    assert xml.count(LINK) == 1
    point = project.parent / "roslyn/PointFact.cs"
    if local:
        point = Path(shutil.copyfile(point, project / "PointFact.cs"))
        xml = xml.replace(LINK, "")
    if probe:
        xml = xml.replace("  </ItemGroup>", '    <Compile Remove="Excluded.cs" />\n  </ItemGroup>')
        (project / "Probe.cs").write_text(PROBE)
        (project / "Excluded.cs").write_text(EXCLUDED)
    if local or probe:
        manifest.write_text(xml)
    return point


def dotnet(root: Path, *args: str | Path) -> str:
    cmd = ["dotnet", *args]
    p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=90)
    if p.returncode:
        raise RuntimeError(cmd, p.stdout[-1200:], p.stderr[-600:])
    return p.stdout


def restore(root: Path, inputs: Path) -> None:
    dotnet(root, "restore", PROJECT, "--source", inputs / "nuget", "-p:NuGetAudit=false")
    assets = json.loads((root / "obj/project.assets.json").read_bytes())["project"]["restore"]
    assert assets["projectPath"] == str(root / PROJECT) and assets["originalTargetFrameworks"] == [
        "net11.0"
    ]


def reference(root: Path, point: Path, helper: Path) -> None:
    raw = dotnet(root, "msbuild", PROJECT, "-getItem:Compile")
    items = json.loads(raw)["Items"]["Compile"]
    files = {Path(i["FullPath"]).resolve() for i in items}
    expected = {point, root / "Program.cs", root / "CallFact.cs"}
    if (root / "Probe.cs").exists():
        expected.add(root / "Probe.cs")
    assert files == expected, files
    dotnet(
        root,
        "build",
        PROJECT,
        "--no-restore",
        "-t:Rebuild",
        "-p:UseSharedCompilation=false",
        "-v:q",
    )
    print("compiled", sorted(str(p.relative_to(root.parent)) for p in files))
    request = dict(
        root=str(root),
        managed=True,
        build=dict(project=PROJECT, framework="net11.0", configuration="Debug"),
    )
    raw = subprocess.check_output(
        ["dotnet", helper, "--describe"],
        input=json.dumps(request),
        text=True,
        cwd=helper.parent,
        timeout=90,
    )
    desc = json.loads(raw)
    if point.parent == root:
        documents = {root / p for p in desc["documents"] if not p.startswith("obj/")}
        assert documents == files, desc
    else:
        assert desc == {"gap": "InvalidDataException"}, desc
    print("description", desc.get("gap", desc.get("documents")))


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).digest()
        for p in root.rglob("*")
        if p.is_file()
    }


def setup(inputs: Path, local: bool) -> tuple[Path, Path, Path, Path]:
    base = Path.cwd()
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(base / "home")
    shutil.copytree(inputs / "grammars", cache, dirs_exist_ok=True)
    store = Path(os.environ["SYNAPSE_DATA_DIR"]) / "managed/csharp"
    shutil.copytree(inputs / "csharp", store / "v1")
    (store / "active").write_bytes(b"v1")
    helper = store / "v1/RoslynProject.dll"
    tree = base / "synapse"
    shutil.copytree(inputs / "synapse", tree)
    inventory(tree)
    root = tree / DIR
    ref = base / "reference" / DIR
    shutil.copytree(tree / "backends", ref.parent)
    point = configure(ref, local, probe=False)
    restore(ref, inputs)
    reference(ref, point, helper)
    point = configure(root, local, probe=True)
    ref = base / "instrumented" / DIR
    shutil.copytree(tree / "backends", ref.parent)
    restore(ref, inputs)
    restore(root, inputs)
    return root, point, ref, helper


def doctor(root: Path, trust: bool) -> None:
    env = dict(os.environ)
    if trust:
        env["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
    raw = subprocess.check_output(
        ["synapse", "doctor", "--path", root, "--json"], env=env, timeout=60
    )
    checks = json.loads(raw)["checks"]
    assert all(c["status"] == "ok" for c in checks), checks
    (message,) = [c["message"] for c in checks if c["name"] == "server_instructions"]
    assert "structural navigation" in message and ("verified call paths" in message) == trust
    print("doctor", root.name, trust, message)


async def endpoints(
    client: ClientSession, root: Path, project: Path, point: Path
) -> dict[str, str]:
    names = {}
    for file, terms in [("Probe.cs", ["Local", "Leaf", "ReadPoint"]), ("Excluded.cs", ["Hidden"])]:
        scope = (project / file).relative_to(root).as_posix()
        rows = await matches_in(client, root, scope, *terms)
        for name in terms:
            (key,) = [h for n, _, h in rows if n == name]
            names[name] = key
    visible = point.is_relative_to(root)
    scope = point.relative_to(root).as_posix() if visible else point.name
    rows = await matches_in(client, root, scope, "Query")
    if visible:
        (names["Query"],) = [h for n, line, h in rows if n == "Query" and line == 6]
    else:
        assert not rows, rows
    for name, text in (("ReadPoint", "PointFact.Query(c, t, 0)"), ("Hidden", "Probe.Leaf()")):
        result = await call(client, root, symbols=[names[name]], focus="source")
        assert text in result["symbols"][0]["src"]["text"]
    print("endpoints", root.name, sorted(names))
    return names


async def path(
    client: ClientSession, root: Path, names: dict[str, str], start: str
) -> dict[str, Any]:
    end = "Query" if start == "ReadPoint" else "Leaf"
    keys = [names[start], names[end]]
    page = await call(client, root, symbols=keys, mode="path", focus="source")
    cov = page["coverage"]
    assert not cov["exhaustive"] and not cov.get("limits_hit"), page
    if page["status"] == "found":
        assert [n["h"] for n in page["nodes"]] == keys
        (hop,) = page["hops"]
        assert hop["line"] == {"ReadPoint": 6, "Local": 4, "Hidden": 1}[start]
        assert end + "(" in json.dumps(page["src"])
    else:
        assert not {"src", "nodes", "hops"}.intersection(page), page
    return page


async def structural(
    client: ClientSession, root: Path, names: dict[str, str], *, duplicate: bool = False
) -> None:
    for start in ("Local", "Hidden", "ReadPoint"):
        if start == "ReadPoint" and "Query" not in names:
            continue
        page = await path(client, root, names, start)
        assert page["coverage"]["scope"] == "indexed-exact-scoped-calls"
        expected = "not-found" if duplicate and start == "ReadPoint" else "found"
        assert page["status"] == expected, page
        print("structural", root.name, start, page["status"])


async def verified(client: ClientSession, root: Path, names: dict[str, str]) -> str:
    async with asyncio.timeout(90):
        while True:
            page = await path(client, root, names, "ReadPoint")
            if page["status"] == "found":
                break
            assert page["status"] in ("stale", "unavailable"), page
            await asyncio.sleep(0.25)
    generation = str(page["coverage"]["generation"])
    for current in (page, await path(client, root, names, "Local")):
        cov = current["coverage"]
        assert cov["scope"] == "verified-backend-calls" and cov["provider"] == "Roslyn"
        assert cov["generation"] == generation and current["hops"][0]["res"] == "backend"
    excluded = await path(client, root, names, "Hidden")
    assert excluded["status"] == "outside-build" and excluded["coverage"]["outside_build"] == [
        "start"
    ]
    assert excluded["coverage"]["generation"] == generation
    print("verified", generation, "Hidden outside-build")
    return generation


async def withheld(client: ClientSession, root: Path, names: dict[str, str]) -> None:
    states = []
    for _ in range(3):
        for start in ("Local", "Hidden", "ReadPoint"):
            if start == "ReadPoint" and "Query" not in names:
                continue
            page = await path(client, root, names, start)
            assert page["coverage"]["scope"] == "verified-backend-calls"
            assert (
                page["status"] in ("unavailable", "stale") and "generation" not in page["coverage"]
            ), page
            states.append(page["status"])
        await asyncio.sleep(0.25)
    print("withheld", states)


def save(path: Path, text: str) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(text)
    temp.replace(path)


async def exercise(inputs: Path, local: bool) -> None:
    root, point, ref, helper = setup(inputs, local)
    tree = root.parent.parent
    other = ref.parent / point.relative_to(root.parent)
    original = point.read_text()
    assert original.count(ORIGINAL) == 1
    before = snapshot(tree)
    assets = root / "obj/project.assets.json"
    stamp = assets.stat()
    generations = set()
    if local:
        single = Path.cwd() / "single"
        shutil.copytree(tree, single)
        (single / "backends/roslyn/PointFact.cs").unlink()
        try:
            async with session(single) as control:
                names = await endpoints(control, single, single / DIR, single / DIR / point.name)
                await structural(control, single, names)
        finally:
            cli("watch", "stop", "--workspace", single).check_returncode()
    try:
        async with session(tree) as parent, session(root) as plain:
            outer = await endpoints(parent, tree, root, point)
            inner = await endpoints(plain, root, root, point)
            await structural(parent, tree, outer, duplicate=local)
            await structural(plain, root, inner)
            doctor(tree, False)
            doctor(root, False)
            doctor(root, True)
            assert snapshot(tree) == before
            async with session(root, trust=True) as trusted:
                assert await endpoints(trusted, root, root, point) == inner
                await structural(trusted, tree, outer, duplicate=local)
                for stage, marker in (
                    ("initial", ORIGINAL),
                    ("edited", EDIT),
                    ("restored", ORIGINAL),
                ):
                    print("stage", stage)
                    if stage != "initial":
                        for file in (point, other):
                            save(file, original.replace(ORIGINAL, marker))
                    if local and stage != "initial":
                        immediate = await path(trusted, root, inner, "ReadPoint")
                        print("after save", immediate["status"])
                        assert immediate["status"] in ("stale", "unavailable"), immediate
                    await edited(parent, tree, [outer["Query"]], marker)
                    if local:
                        await edited(trusted, root, [inner["Query"]], marker)
                    reference(ref, other, helper)
                    await structural(parent, tree, outer, duplicate=local)
                    await structural(plain, root, inner)
                    if local:
                        generation = await verified(trusted, root, inner)
                        assert generation not in generations
                        generations.add(generation)
                    else:
                        assert await endpoints(trusted, root, root, point) == inner
                        await withheld(trusted, root, inner)
                    print("writes", stage, sorted(snapshot(tree).keys() - before.keys()))
                if local:
                    print("stage relink")
                    manifest = root / PROJECT
                    xml = manifest.read_text()
                    switch = xml.replace(
                        '    <Compile Remove="Excluded.cs" />',
                        LINK + '    <Compile Remove="Excluded.cs;PointFact.cs" />',
                    )
                    assert switch != xml
                    for folder in (root, ref):
                        save(folder / PROJECT, switch)
                    await withheld(trusted, root, inner)
                    reference(ref, ref.parent / "roslyn/PointFact.cs", helper)
                    await withheld(trusted, root, inner)
                    await structural(plain, root, inner)
                    for folder in (root, ref):
                        save(folder / PROJECT, xml)
                    reference(ref, other, helper)
                    generation = await verified(trusted, root, inner)
                    assert generation not in generations
                    generations.add(generation)
            doctor(root, True)
            async with session(root, trust=True) as fresh:
                assert await endpoints(fresh, root, root, point) == inner
                if local:
                    assert await verified(fresh, root, inner) not in generations
                else:
                    await asyncio.sleep(5)
                    await withheld(fresh, root, inner)
            print("restart", local)
        after = snapshot(tree)
        assert before.items() <= after.items()
        added = sorted(after.keys() - before.keys())
        assert added and all(p.startswith(f"{DIR}/obj/Debug/net11.0/") for p in added), added
        assert (stamp.st_ino, stamp.st_mtime_ns) == (
            assets.stat().st_ino,
            assets.stat().st_mtime_ns,
        )
        print("final writes", added)
    finally:
        for folder in (root, tree):
            cli("watch", "stop", "--workspace", folder).check_returncode()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    if len(sys.argv) != 3 or sys.argv[2] not in ("linked", "local"):
        raise SystemExit("Expected inputs and linked or local")
    asyncio.run(exercise(Path(sys.argv[1]), sys.argv[2] == "local"))
