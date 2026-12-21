"""Compare explicit C# targets with installed selection on the same restored project."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import unavailable
from research.navigation.native29 import restore, route, serilog
from research.navigation.native36 import PROJECT
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.semantics import Evidence, RoslynCalls, Snapshot, bind
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

OLD, NEW = "net9.0", "net11.0"
BOTH = PROJECT.replace(
    "<TargetFramework>net11.0</TargetFramework>",
    "<TargetFrameworks>net9.0;net11.0</TargetFrameworks>",
)
SOURCE = """#if NET9_0
using Key = System.Int32;
#else
using Key = System.Int64;
#endif
class Program
{
    static int Same() => Common();
    static int Common() => 1;
    static int Choose() => Pick(default(Key));
    static int Pick(int value) => 11;
    static int Pick(long value) => 22;
    static int Optional()
    {
#if NET11_0
        return Extra();
#else
        return 0;
#endif
    }
    static int Extra() => 40;
    static void Main() => System.Console.WriteLine($"{Same()} {Choose()} {Optional()}");
}
"""
CS = "Program.cs"
APP = "App.csproj"
ASSETS = "obj/project.assets.json"


def fixture(root: Path, dotnet: Path, project: str) -> None:
    root.mkdir()
    (root / CS).write_text(SOURCE)
    (root / APP).write_text(project)
    restore(root, dotnet)


def analyze(
    root: Path, dotnet: Path, helper: Path, name: str, target: str
) -> tuple[Snapshot, dict[tuple[str, int], tuple[Evidence, ...]]]:
    version = subprocess.check_output([dotnet, helper, "--version"], text=True).strip()
    query = RoslynCalls(dotnet, helper, name)
    options = dict(project=name, configuration="Debug", framework=target)
    description = subprocess.check_output(
        [dotnet, helper, "--describe"],
        input=json.dumps(dict(root=str(root), build=options)),
        text=True,
        timeout=60,
    )
    build = json.loads(description)
    (project,) = build["projects"]
    print(
        name,
        target,
        project["language"],
        project["references"],
        len(build["files"]),
        project["defines"],
    )
    assert build["framework"] == target
    assert target.upper().replace(".", "_") in project["defines"]
    sources = {f: (root / f).read_bytes() for f in build["files"]}
    snap = Snapshot.capture(
        root, sources, provider="Roslyn", version=version, build=description, generation=target
    )
    facts = query(snap, sources, Event())
    return snap, facts


def compare(root: Path, dotnet: Path, helper: Path) -> None:
    fixture(root, dotnet, BOTH)
    assets = (root / ASSETS).read_bytes()
    restored = json.loads(assets)["project"]["restore"]
    assert set(restored["originalTargetFrameworks"]) == {OLD, NEW}
    assert not index_workspace(root).failed_files
    previous: Snapshot | None = None
    for target, expected in [(OLD, "1 11 0"), (NEW, "1 22 40")]:
        subprocess.run(
            [dotnet, "build", "--no-restore", "-f", target, "-v:q"], cwd=root, check=True
        )
        output = subprocess.check_output([dotnet, root / f"bin/Debug/{target}/App.dll"], text=True)
        assert output.strip() == expected and (root / ASSETS).read_bytes() == assets
        snap, facts = analyze(root, dotnet, helper, APP, target)
        assert facts.pop((CS, SOURCE.index("WriteLine"))) == ()
        edges = [(8, 9), (10, 11 if target == OLD else 12), (22, 8), (22, 10), (22, 13)]
        assert (CS, SOURCE.index("Pick(")) in facts
        assert ((CS, SOURCE.index("Extra(")) in facts) == (target == NEW)
        if target == NEW:
            edges.append((13, 21))
        with SymbolIndex(db_path(root), read_only=True).read_session() as reads:
            handles = {s.start_line: symbol_handle(s.id) for s in reads.list_symbols_for_file(CS)}
            actual = set()
            for (file, offset), (fact,) in facts.items():
                bound = bind(reads, fact, snap)
                assert file == CS and bound.call_site, (fact, bound.gap)
                if offset == SOURCE.index("Pick("):
                    assert bound.handle == handles[11 if target == OLD else 12]
                actual.add((bound.owner_handle, bound.handle))
                if previous:
                    assert bind(reads, fact, previous).gap == "stale"
            assert len(facts) == len(edges) and actual == {
                (handles[a], handles[b]) for a, b in edges
            }
        previous = snap
        managed = subprocess.check_output(
            [dotnet, helper, "--describe"],
            input=json.dumps(dict(root=str(root), build=json.loads(snap.build), managed=True)),
            text=True,
            timeout=60,
        )
        print("explicit", output.strip(), len(edges), "managed", managed.strip())
        assert json.loads(managed) == {"gap": "unsupported SDK project"}
    assert (root / ASSETS).read_bytes() == assets


def compare_serilog(root: Path, cache: Path, dotnet: Path, helper: Path) -> None:
    serilog(root, dotnet, cache / "cycle05/roots/serilog-4.2.0")
    path = root / "Serilog.csproj"
    save(
        path,
        path.read_text().replace(
            "<TargetFramework>net9.0</TargetFramework>",
            "<TargetFrameworks>net8.0;net9.0</TargetFrameworks>",
        ),
    )
    restore(root, dotnet)
    assets = (root / ASSETS).read_bytes()
    assert set(json.loads(assets)["project"]["restore"]["originalTargetFrameworks"]) == {
        "net8.0",
        "net9.0",
    }
    assert not index_workspace(root).failed_files
    results = []
    for target in ("net8.0", "net9.0"):
        subprocess.run(
            [dotnet, "build", "--no-restore", "-f", target, "-v:q"], cwd=root, check=True
        )
        snap, facts = analyze(root, dotnet, helper, path.name, target)
        edges = {}
        with SymbolIndex(db_path(root), read_only=True).read_session() as reads:
            for site, rows in facts.items():
                if rows and rows[0].role == "call":
                    bound = bind(reads, rows[0], snap)
                    assert bound.call_site and bound.owner_handle and bound.handle, (
                        site,
                        bound.gap,
                    )
                    edges[site] = (bound.owner_handle, bound.handle)
        results.append(edges)
    assert results[0] == results[1] and len(results[0]) == 581
    assert (root / ASSETS).read_bytes() == assets
    print("Serilog identical direct calls", len(results[0]))


async def exercise(root: Path, dotnet: Path, python: Path) -> None:
    fixture(root, dotnet, PROJECT)
    project = root / APP
    assets = root / ASSETS
    async with session(python, root, None, False) as plain:
        terms = ["Same", "Common", "Choose", "Pick", "Optional", "Extra"]
        keys = orient_handles(await call(plain, None, terms=terms))
        handles = {
            line: h for (name, file, line), h in keys.items() if file == CS and name in terms
        }
        same = [handles[8], handles[9]]
        extra = [handles[13], handles[21]]
        old = [handles[10], handles[11]]
        new = [handles[10], handles[12]]
        baseline = await call(plain, None, symbols=same, mode="path")
        page = json.loads(baseline)
        assert (
            page["status"] == "found" and page["coverage"]["scope"] == "indexed-exact-scoped-calls"
        ), page
        seen: set[str] = set()
        async with session(python, root, root, True) as active:

            async def check(target: str) -> None:
                generation = await route(active, same, [8])
                assert generation not in seen
                seen.add(generation)
                selected, rejected = (old, new) if target == OLD else (new, old)
                assert await route(active, selected, [10]) == generation
                if target == NEW:
                    assert await route(active, extra, [16]) == generation
                for pair in [rejected, extra] if target == OLD else [rejected]:
                    result = json.loads(await call(active, None, symbols=pair, mode="path"))
                    assert (
                        result["status"] == "not-found"
                        and result["coverage"]["generation"] == generation
                    ), result
                    assert not result["coverage"]["limits_hit"]
                print("verified", len(seen), target)

            await check(NEW)
            initial = assets.read_bytes()
            assets.unlink()
            await unavailable(active, new)
            async with session(python, root, root, False) as missing:
                assert await call(missing, None, symbols=same, mode="path") == baseline
            assert not assets.exists()
            assets.write_bytes(initial)
            await check(NEW)

            save(project, BOTH)
            await unavailable(active, new)
            restore(root, dotnet)
            dual = assets.read_bytes()
            assert set(json.loads(dual)["project"]["restore"]["originalTargetFrameworks"]) == {
                OLD,
                NEW,
            }
            async with session(python, root, root, False) as ambiguous:
                for pair in (same, old, new, extra):
                    await unavailable(active, pair)
                    assert await call(ambiguous, None, symbols=pair, mode="path") == await call(
                        plain, None, symbols=pair, mode="path"
                    )
                assert await call(plain, None, symbols=same, mode="path") == baseline
                assert assets.read_bytes() == dual
                print("dual restore structural, verified routes withdrawn")
                save(project, PROJECT.replace(NEW, OLD))
                await unavailable(active, old)
                restore(root, dotnet)
                await check(OLD)
                assert await call(ambiguous, None, symbols=same, mode="path") == baseline
            save(project, PROJECT)
            await unavailable(active, old)
            restore(root, dotnet)
            await check(NEW)
            assert (root / CS).read_text() == SOURCE
            assert await call(plain, None, symbols=same, mode="path") == baseline


def run(build: Path, base: Path) -> None:
    tool = shutil.which("dotnet")
    assert tool
    dotnet = Path(tool)
    helper = build / "csharp/out/bin/RoslynProject/release"
    os.environ.update(
        SYNAPSE_DATA_DIR=str(base / "data"),
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_SHARED_WATCH="1",
        SYNAPSE_WATCH_EVENTS="1",
    )
    shutil.copytree(helper, base / "data/roslyn")
    compare(base / "compiled", dotnet, helper / "RoslynProject.dll")
    compare_serilog(base / "serilog", build.parent, dotnet, helper / "RoslynProject.dll")
    root = base / "live"
    try:
        asyncio.run(exercise(root, dotnet, build / "venv/bin/python"))
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp).resolve())
