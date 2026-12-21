"""An explicitly loaded C# project with a compiler-checked dependency and build switch."""

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from research.engine.worktree_seed import verify
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_target, inspect_symbols
from synapse.core.semantics import Evidence, RoslynPoint, Snapshot
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

PROJECT = "App/App.csproj"
CALLER = "App/Program.cs"
FACTORY = "Library/Factory.cs"


def fixture(root: Path) -> None:
    for name in ("App", "Library"):
        (root / name).mkdir(parents=True, exist_ok=True)
        extra = (
            '<ItemGroup><ProjectReference Include="../Library/Library.csproj" /></ItemGroup>'
            if name == "App"
            else ""
        )
        kind = "Exe" if name == "App" else "Library"
        (root / name / f"{name}.csproj").write_text(f"""<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net11.0</TargetFramework>
    <OutputType>{kind}</OutputType>
    <NuGetAudit>false</NuGetAudit>
  </PropertyGroup>
  <PropertyGroup Condition="'$(Configuration)' == 'Release'">
    <DefineConstants>$(DefineConstants);CONCRETE</DefineConstants>
  </PropertyGroup>
  {extra}
</Project>
""")
    (root / "Library/Service.cs").write_text("""public interface IService { int Run(int x); }
public class Service : IService {
    int IService.Run(int x) => 11;
    public int Run(long x) => 22;
    public int Run(string s) => 33;
}
""")
    (root / "Library/Factory.cs").write_text("""public static class Factory {
#if CONCRETE
    public static Service Create() => new Service();
#else
    public static IService Create() => new Service();
#endif
}
""")
    (root / "App/Program.cs").write_text("""class Program {
    static void Main() {
        var a = Factory.Create();
        /* 🌍 */ System.Console.WriteLine(a.Run(1));
        System.Console.WriteLine(new Service().Run("ok"));
    }
}
""")


def restore(dotnet: Path, root: Path) -> None:
    subprocess.run([dotnet, "restore", PROJECT, "--source", str(root)], cwd=root, check=True)


def elapsed(start: float) -> float:
    return round((monotonic() - start) * 1000, 1)


def run(base: Path, dotnet: Path, helper: Path) -> None:
    root = base / "live"
    fixture(root)
    restore(dotnet, root)
    version = subprocess.check_output([dotnet, helper, "--version"], text=True).strip()
    print(version)
    factory = root / FACTORY
    original = factory.read_text()
    edited = original.replace("IService Create", "Service Create")
    caller = (root / CALLER).read_bytes()
    offset = caller.index(b"Run")
    point = RoslynPoint(dotnet, helper, CALLER, offset, PROJECT)

    def describe(configuration: str) -> str:
        start = monotonic()
        request = dict(
            root=str(root),
            build=dict(project=PROJECT, framework="net11.0", configuration=configuration),
        )
        output = subprocess.check_output(
            [dotnet, helper, "--describe"], input=json.dumps(request), text=True
        )
        manifest = json.loads(output)
        app, library = manifest["projects"]
        assert app["links"] == [library["name"]] == ["Library/Library.csproj"]
        assert ("CONCRETE" in library["defines"]) == (configuration == "Release")
        assert CALLER in manifest["files"] and FACTORY in manifest["files"]
        print("load", configuration, elapsed(start), len(manifest["files"]), app["references"])
        return output

    debug, release = describe("Debug"), describe("Release")
    build = debug

    def inputs() -> tuple[str, dict[str, bytes]]:
        selected = build
        return selected, {f: (root / f).read_bytes() for f in json.loads(selected)["files"]}

    late: list[Evidence] = []
    race = Event()

    def produce(
        snap: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        nonlocal build
        batch = point(snap, sources, cancel)
        if race.is_set() and not late:
            late.extend(batch[CALLER, offset])
            build = debug
        return batch

    host = SemanticWorkspace(
        root, provider="Roslyn", version=version, inputs=inputs, produce=produce
    )
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        cls = next(s for s in reads.list_symbols_for_file(FACTORY) if s.name == "Factory")
    source = InspectRequest((symbol_handle(cls.id),), focus="source")

    def visible(text: str) -> bool:
        wire = json.loads(inspect_symbols(index, source, workspace_root=root))
        return bool(
            wire["symbols"] and wire["symbols"][0].get("src", {}).get("text") == text.rstrip()
        )

    def opened(fact: Evidence) -> str | None:
        binding, reply = inspect_backend_target(
            index, (fact,), workspace_root=root, current=host.current
        )
        if reply is None:
            assert binding.gap in ("stale", "unavailable"), binding
            return None
        assert binding.role == fact.role and binding.call_site is None
        return str(json.loads(reply)["symbols"][0]["sig"])

    def check(label: str, start: float, concrete: bool) -> Evidence:
        text = factory.read_text()
        source_ms = None
        while monotonic() - start < 45:
            if source_ms is None and visible(text):
                source_ms = elapsed(start)
            facts = host.at(CALLER, offset)
            if facts and (signature := opened(facts[0])) and source_ms is not None:
                break
            sleep(0.02)
        else:
            raise TimeoutError((label, host.error, source_ms, host.current()))
        print(label, source_ms, elapsed(start), [(f.role, f.symbol) for f in facts], flush=True)
        first = facts[0]
        assert first.snapshot.build == build and first.role == "declaration"
        assert first.targets[0].file == "Library/Service.cs"
        assert first.symbol == ("Service.Run(long)" if concrete else "IService.Run(int)")
        assert ("Run(long x)" if concrete else "Run(int x)") in signature
        if concrete:
            assert len(facts) == 1
        else:
            assert len(facts) == 2 and facts[1].role == "candidate" and opened(facts[1])
        calls = host.calls()
        assert calls and not calls.outgoing and not calls.incoming
        return first

    def save(text: str) -> float:
        temp = root / "save.tmp"
        temp.write_text(text)
        temp.replace(factory)
        return monotonic()

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch():
            first = check("initial", monotonic(), False)
            start = save(edited)
            assert opened(first) is None
            changed = check("factory", start, True)
            restored = check("reverted", save(original), False)
            assert opened(changed) is None
            start = monotonic()
            build = release
            assert opened(restored) is None
            selected = check("release", start, True)
            second = caller.rindex(b"Run")
            other = replace(point, offset=second)(selected.snapshot, inputs()[1], Event())
            (string,) = other[CALLER, second]
            assert string.symbol == "Service.Run(string)" and opened(string)
            race.set()
            host.invalidate()
            check("late reply", monotonic(), False)
            assert late[0].symbol == "Service.Run(long)" and opened(late[0]) is None
            project = root / PROJECT
            valid = project.read_text()
            project.write_text(valid.replace("Library.csproj", "Absent.csproj"))
            assert host.current() is None
            deadline = monotonic() + 40
            while not host.error:
                assert monotonic() < deadline and host.current() is None
                sleep(0.02)
            assert host.error == "Incomplete or changed Roslyn project", host.error
            assert visible(original) and not host.at(CALLER, offset)
            print("missing reference", host.error, flush=True)
            project.write_text(valid)
            final = check("recovered", monotonic(), False)
            assert (root / CALLER).read_bytes() == caller
        assert host.current() is None
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    graph = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "clean")):
        assert not index_workspace(root, force=True).failed_files
        assert verify(root) == graph and describe("Debug") == debug
        fresh = point(final.snapshot, inputs()[1], Event())
        assert fresh[CALLER, offset][0] == final
    print("Clean parity")

    service = root / "Library/Service.cs"
    service.write_text(
        service.read_text().replace(
            "public int Run(string", "public int Run(int[] a) => 44; public int Run(string"
        )
    )
    (root / CALLER).write_bytes(caller.replace(b'"ok"', b"null"))
    data = inputs()[1]
    ambiguous = Snapshot.capture(
        root, data, provider="Roslyn", version=version, build=debug, generation="ambiguous"
    )
    alts = replace(point, offset=second)(ambiguous, data, Event())[CALLER, second]
    # Roslyn reports the whole candidate set, including the numeric overload.
    assert {(f.role, f.symbol) for f in alts} == {
        ("alternative", "Service.Run(long)"),
        ("alternative", "Service.Run(string)"),
        ("alternative", "Service.Run(int[])"),
    }
    print("Ambiguous overloads stayed separate")

    control = base / "compiler"
    fixture(control)
    restore(dotnet, control)
    for config, text, expected in (
        ("Debug", original, "11"),
        ("Debug", edited, "22"),
        ("Release", original, "22"),
    ):
        (control / FACTORY).write_text(text)
        subprocess.run(
            [dotnet, "build", PROJECT, "-c", config, "--no-restore", "-v:q", "--no-incremental"],
            cwd=control,
            check=True,
        )
        result = subprocess.check_output(
            [dotnet, control / f"App/bin/{config}/net11.0/App.dll"], text=True
        )
        assert result.splitlines() == [expected, "33"], result
        print("compiler", config, result.splitlines())


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_WATCH_EVENTS="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        ):
            run(base, Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
