"""Exercise Roslyn project freshness when only a transitive MSBuild import changes."""

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from research.engine.worktree_seed import verify
from research.navigation.native18 import CALLER, PROJECT, elapsed, fixture, restore
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_target, inspect_symbols
from synapse.core.semantics import Evidence, RoslynPoint, Snapshot
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

OPTIONS = "Options.props"
RULES = "Library/Rules.targets"
OFF = "<Project />"
ON = """<Project>
  <PropertyGroup>
    <DefineConstants>$(DefineConstants);CONCRETE</DefineConstants>
  </PropertyGroup>
</Project>"""


def setup(root: Path, dotnet: Path) -> None:
    fixture(root)
    library = root / "Library/Library.csproj"
    library.write_text(
        library.read_text().replace("</Project>", '<Import Project="Rules.targets" /></Project>')
    )
    (root / RULES).write_text("""<Project>
  <Import Project="../Options.props" Condition="'$(Configuration)' == 'Debug'" />
  <Import Project="../Other.props" Condition="'$(Configuration)' == 'Release'" />
</Project>""")
    (root / OPTIONS).write_text(OFF)
    (root / "Other.props").write_text(ON)
    restore(dotnet, root)


def compiler(root: Path, dotnet: Path) -> None:
    setup(root, dotnet)
    for contents, expected in ((OFF, "11"), (ON, "22")):
        (root / OPTIONS).write_text(contents)
        subprocess.run(
            [dotnet, "build", PROJECT, "--no-restore", "--no-incremental", "-v:q"],
            cwd=root,
            check=True,
        )
        output = subprocess.check_output(
            [dotnet, root / "App/bin/Debug/net11.0/App.dll"], text=True
        ).splitlines()
        assert output == [expected, "33"], output
        print("compiler", output)


def run(base: Path, dotnet: Path, helper: Path) -> None:
    root = base / "live"
    setup(root, dotnet)
    props = root / OPTIONS
    version = subprocess.check_output([dotnet, helper, "--version"], text=True).strip()
    caller = (root / CALLER).read_bytes()
    offset = caller.index(b"Run")
    point = RoslynPoint(dotnet, helper, CALLER, offset, PROJECT)
    request = json.dumps(
        dict(
            root=str(root), build=dict(project=PROJECT, framework="net11.0", configuration="Debug")
        )
    )

    def describe() -> str:
        output = subprocess.check_output(
            [dotnet, helper, "--describe"], input=request, text=True, timeout=30
        )
        manifest = json.loads(output)
        assert "gap" not in manifest, manifest
        files = manifest["files"]
        assert {RULES, OPTIONS} <= set(files) and "Other.props" not in files
        assert ("CONCRETE" in manifest["projects"][1]["defines"]) == (props.read_text() == ON)
        return output

    build = original = describe()

    def inputs() -> tuple[str, dict[str, bytes]]:
        selected = build
        return selected, {f: (root / f).read_bytes() for f in json.loads(selected)["files"]}

    def save(text: str) -> float:
        temp = root / "save.tmp"
        temp.write_text(text)
        temp.replace(props)
        return monotonic()

    before = inputs()[1]
    late: list[Evidence] = []
    race = Event()

    def produce(
        snap: Snapshot, data: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        batch = point(snap, data, cancel)
        if race.is_set() and not late and batch:
            late.append(batch[CALLER, offset][0])
            save(OFF)
        return batch

    host = SemanticWorkspace(
        root, provider="Roslyn", version=version, inputs=inputs, produce=produce
    )
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        main = next(s for s in reads.list_symbols_for_file(CALLER) if s.name == "Main")
    source = InspectRequest((symbol_handle(main.id),), focus="source")

    def structural() -> None:
        wire = inspect_symbols(index, source, workspace_root=root)
        assert "a.Run(1)" in json.loads(wire)["symbols"][0]["src"]["text"]

    def withheld(old: Evidence) -> None:
        assert host.current() is None and not host.at(CALLER, offset)
        binding, reply = inspect_backend_target(
            index, (old,), workspace_root=root, current=host.current
        )
        assert reply is None and binding.gap in ("stale", "unavailable")
        structural()

    def check(label: str, start: float, concrete: bool) -> Evidence:
        while not (facts := host.at(CALLER, offset)):
            assert elapsed(start) < 45000, (label, host.error)
            sleep(0.02)
        fact = facts[0]
        assert fact.role == "declaration" and fact.snapshot.build == build
        assert fact.symbol == ("Service.Run(long)" if concrete else "IService.Run(int)")
        _, reply = inspect_backend_target(index, (fact,), workspace_root=root, current=host.current)
        assert (
            reply
            and ("Run(long x)" if concrete else "Run(int x)")
            in json.loads(reply)["symbols"][0]["sig"]
        )
        print(label, elapsed(start), fact.symbol, flush=True)
        return fact

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch():
            first = check("initial", monotonic(), False)
            start = save(ON)
            withheld(first)
            print("withdraw and read", elapsed(start))
            assert inputs()[1] == before | {OPTIONS: ON.encode()}
            build = describe()
            assert build != original
            changed = check("props", start, True)
            props.unlink()
            withheld(changed)
            assert "gap" in json.loads(
                subprocess.check_output(
                    [dotnet, helper, "--describe"], input=request, text=True, timeout=30
                )
            )
            withheld(changed)
            restored = check("restored", save(ON), True)
            assert restored.snapshot.generation != changed.snapshot.generation
            race.set()
            host.invalidate()
            start = monotonic()
            while props.read_text() != OFF:
                assert elapsed(start) < 45000, host.error
                sleep(0.02)
            assert late[0].symbol == "Service.Run(long)"
            withheld(late[0])
            build = describe()
            assert build == original
            final = check("late reply", start, False)
            assert inputs()[1] == before
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    graph = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "clean")):
        assert not index_workspace(root, force=True).failed_files and verify(root) == graph
        assert describe() == original
        assert point(final.snapshot, inputs()[1], Event())[CALLER, offset][0] == final
    print("Clean parity", len(before), "inputs")
    # The evaluated settings stay identical. Only the import hash can reject this request.
    save(OFF + "\n")
    assert describe() == original
    try:
        point(final.snapshot, before, Event())
    except ValueError as error:
        assert str(error) == "Incomplete or changed Roslyn project"
    else:
        raise AssertionError("Accepted stale MSBuild import bytes")
    print("Rejected stale import hash")
    compiler(base / "compiler", dotnet)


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
