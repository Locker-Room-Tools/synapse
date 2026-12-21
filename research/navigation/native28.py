"""Check Roslyn call paths against compiler runs on an explicitly trusted fixture."""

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
from research.navigation.native18 import CALLER, FACTORY, PROJECT, elapsed
from research.navigation.native22 import OFF, ON, OPTIONS, setup
from research.navigation.native25 import save
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_path, inspect_symbols
from synapse.core.semantics import Evidence, RoslynCalls, Snapshot, bind
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

SERVICE = "Library/Service.cs"


def fixture(root: Path, dotnet: Path) -> None:
    setup(root, dotnet)
    service = root / SERVICE
    service.write_text(
        service.read_text().replace(
            "=> 33;",
            """=> Leaf();
    static int Leaf() => 33;
    public static int Unused() => 44;
    public virtual int Virtual() => 55;""",
        )
    )
    caller = root / CALLER
    text = caller.read_text().replace("        /*", '#line 900 "logical.cs"\n        /*')
    text = text.replace(
        "    }",
        """        System.Func<int> group = Service.Unused;
        System.Func<int> nested = () => Service.Unused();
        new Service().Virtual();
    }""",
    )
    caller.write_bytes(text.replace("\n", "\r\n").encode("utf-8-sig"))


def ambiguous(root: Path) -> None:
    path = root / CALLER
    path.write_bytes(path.read_bytes().replace(b'Run("ok")', b"Run(default)"))


def compiler(root: Path, dotnet: Path) -> None:
    fixture(root, dotnet)
    command = [str(dotnet), "build", PROJECT, "--no-restore", "--no-incremental", "-v:q"]
    factory = root / FACTORY
    original = factory.read_text()
    edited = original.replace("IService Create", "Service Create")
    for state, text, expected in ((OFF, original, "11"), (OFF, edited, "22"), (ON, original, "22")):
        (root / OPTIONS).write_text(state)
        factory.write_text(text)
        subprocess.run(command, cwd=root, check=True)
        output = subprocess.check_output(
            [dotnet, root / "App/bin/Debug/net11.0/App.dll"], text=True
        ).splitlines()
        assert output == [expected, "33"], output
        print("compiler", output)
    ambiguous(root)
    bad = subprocess.run(command, cwd=root, capture_output=True, text=True)
    assert bad.returncode and "CS0121" in bad.stdout, bad.stdout
    print("compiler rejected ambiguous overload")


def run(base: Path, dotnet: Path, helper: Path) -> None:
    root = base / "live"
    fixture(root, dotnet)
    props, factory = root / OPTIONS, root / FACTORY
    original = factory.read_text()
    edited = original.replace("IService Create", "Service Create")
    caller = (root / CALLER).read_bytes()
    version = subprocess.check_output([dotnet, helper, "--version"], text=True).strip()
    query = RoslynCalls(dotnet, helper, PROJECT)
    request = json.dumps(
        dict(
            root=str(root), build=dict(project=PROJECT, framework="net11.0", configuration="Debug")
        )
    )

    def describe() -> str:
        value = subprocess.check_output(
            [dotnet, helper, "--describe"], input=request, text=True, timeout=30
        )
        assert OPTIONS in json.loads(value)["files"]
        return value

    build = initial = describe()

    def inputs() -> tuple[str, dict[str, bytes]]:
        selected = build
        return selected, {f: (root / f).read_bytes() for f in json.loads(selected)["files"]}

    late = Event()
    expected: dict[tuple[str, int], tuple[Evidence, ...]] = {}

    def produce(
        snap: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        batch = query(snap, sources, cancel)
        if late.is_set() and batch:
            assert batch[CALLER, caller.index(b"Run")][0].symbol == "Service.Run(long)"
            save(props, OFF)
            late.clear()
        elif batch:
            expected.clear()
            expected.update(batch)
        return batch

    host = SemanticWorkspace(
        root, provider="Roslyn", version=version, inputs=inputs, produce=produce
    )
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        cls = next(s for s in reads.list_symbols_for_file(FACTORY) if s.name == "Factory")
        ids = {
            (file, s.start_line): symbol_handle(s.id)
            for file in (CALLER, SERVICE)
            for s in reads.list_symbols_for_file(file)
            if s.name in {"Main", "Run", "Unused", "Virtual", "Leaf"}
        }
    main = ids[CALLER, 2]
    targets = {line: h for (file, line), h in ids.items() if file == SERVICE}

    def path(line: int) -> dict[str, object]:
        req = InspectRequest((main, targets[line]), mode="path", focus="source")
        return dict(
            json.loads(inspect_backend_path(index, req, workspace_root=root, workspace=host))
        )

    def source() -> None:
        wire = inspect_symbols(index, InspectRequest((main,), focus="source"), workspace_root=root)
        assert "a.Run(1)" in json.loads(wire)["symbols"][0]["src"]["text"]

    def wait_source(text: str, start: float) -> None:
        req = InspectRequest((symbol_handle(cls.id),), focus="source")
        while elapsed(start) < 10000:
            data = json.loads(inspect_symbols(index, req, workspace_root=root))
            if data["symbols"] and data["symbols"][0].get("src", {}).get("text") == text.rstrip():
                print("updated source ms", elapsed(start))
                return
            sleep(0.02)
        raise TimeoutError(FACTORY)

    def withheld() -> None:
        gap = path(4)
        assert gap["status"] == "unavailable" and not {"nodes", "src", "hops"}.intersection(gap), (
            gap
        )
        source()

    def check(label: str, concrete: bool, start: float) -> Snapshot:
        reads_count = 0
        while not (current := host.current()):
            assert elapsed(start) < 45000, (label, host.error)
            source()
            reads_count += 1
            sleep(0.05)
        assert current.build == build and (root / CALLER).read_bytes() == caller
        site = caller.index(b"Run")
        (fact,) = host.at(CALLER, site)
        assert fact.role == ("call" if concrete else "declaration")
        assert fact.symbol == ("Service.Run(long)" if concrete else "IService.Run(int)")
        assert (
            fact.site.original[0] == len(caller[:site].decode("utf-8-sig").encode("utf-16-le")) // 2
        )
        with index.read_session() as reads:
            bound = bind(reads, fact, current)
            assert bound.handle == targets[4 if concrete else 1] and not bound.gap, bound
            assert bool(bound.call_site) == concrete
            if concrete:
                assert bound.owner_handle == main
        assert not host.at(CALLER, caller.index(b"Unused"))
        assert not host.at(CALLER, caller.rindex(b"Unused"))
        assert host.at(CALLER, caller.index(b"Virtual"))[0].role == "declaration"
        calls = host.calls()
        assert calls and dict(calls.excluded) == {
            "declaration": 1 if concrete else 2,
            "unavailable": 2,
        }, calls and calls.excluded
        for line in (1, 3, 4, 5, 6, 7, 8):
            reply = path(line)
            if line not in (5, 6) and not (line == 4 and concrete):
                assert reply["status"] == "not-found", reply
                continue
            assert reply["status"] == "found" and reply["src"], reply
            nodes, hops = reply["nodes"], reply["hops"]
            assert isinstance(nodes, list) and isinstance(hops, list)
            route = [main, targets[5], targets[6]] if line == 6 else [main, targets[line]]
            assert [n["h"] for n in nodes] == route, reply
            assert all(hop["res"] == "backend" for hop in hops)
            first = site if line == 4 else caller.rindex(b"Run")
            assert (hops[0]["file"], hops[0]["line"], hops[0]["column"]) == (
                CALLER,
                5 if line == 4 else 6,
                first - caller.rfind(b"\n", 0, first),
            ), reply
            if line == 6:
                assert hops[1]["file"] == SERVICE and hops[1]["line"] == 5
        print(label, elapsed(start), "ms", reads_count, "source reads", fact.symbol, flush=True)
        return current

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch():
            first = check("initial", False, monotonic())
            start = monotonic()
            save(factory, edited)
            withheld()
            wait_source(edited, start)
            changed = check("factory only", True, start)
            start = monotonic()
            save(factory, original)
            withheld()
            wait_source(original, start)
            reverted = check("reverted", False, start)
            assert first.generation != reverted.generation != changed.generation
            start = monotonic()
            save(props, ON)
            withheld()
            build = describe()
            assert build != initial
            switched = check("import only", True, start)
            props.unlink()
            withheld()
            save(props, ON)
            restored = check("restored", True, monotonic())
            assert restored.generation != switched.generation
            late.set()
            host.invalidate()
            start = monotonic()
            while late.is_set():
                assert elapsed(start) < 45000, host.error
                sleep(0.02)
            withheld()
            build = describe()
            assert build == initial
            final = check("late reply", False, start)
            assert final.hashes == first.hashes
            assert expected and all(host.at(*site) == facts for site, facts in expected.items())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    graph = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "clean")):
        assert not index_workspace(root, force=True).failed_files and verify(root) == graph
        assert describe() == initial
        assert query(final, inputs()[1], Event()) == expected
    print("clean parity", len(expected), "sites")
    ambiguous(root)
    raw = inputs()[1]
    invalid = Snapshot.capture(
        root, raw, provider="Roslyn", version=version, build=build, generation="bad"
    )
    try:
        query(invalid, raw, Event())
    except ValueError as exc:
        assert str(exc) == "Incomplete or changed Roslyn project"
    else:
        raise AssertionError("Published ambiguous project")
    print("ambiguous batch withheld")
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
