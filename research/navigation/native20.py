"""Verify local Go paths across offline imports and dependency-only changes."""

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
from research.navigation.native19 import CALLER, FACTORY, FILES, METHODS, MODULE, elapsed, fixture
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_path, inspect_symbols
from synapse.core.semantics import Evidence, GoProducer, Snapshot
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

DEP = "provider/factory.go"
MOD = (
    FILES["go.mod"]
    + """
require golang.org/x/mod v0.41.0
require example.local/provider v0.0.0
replace example.local/provider => ./provider
"""
)
SWITCHED = MOD + "replace golang.org/x/mod => golang.org/x/mod v0.43.0\n"
SUM = """golang.org/x/mod v0.41.0 h1:qJmnOUb4YB+FsEuM3HcWucdZASCPGhsX6uljO6pog0c=
golang.org/x/mod v0.41.0/go.mod h1:Ek9pY8RKWXwsWvd3rQiHYtMqkjSUV+s1Rj7j4H5Ur6o=
golang.org/x/mod v0.43.0 h1:MFuq5J6s35W9D3IjkwyWc9vHh0nENOrt5K8Iof4ofmg=
golang.org/x/mod v0.43.0/go.mod h1:4ec1JnuyBz5+FIVhg86UsA39YG8BpnrZdJYSNHmGzHY=
"""
BLUE = """package provider

import svc "example.local/probe/service"

func Make() svc.Blue { return svc.Blue{} }
"""
GREEN = BLUE.replace("Blue", "Green")
PROGRAM = """package main

import (
    "strings"
    "golang.org/x/mod/semver"
    "example.local/provider"
    svc "example.local/probe/service"
)

func direct() int { return svc.Make().Run() }
func viaDependency() int { return provider.Make().Run() }
func IsValid(s string) bool { return false }
func main() {
    println(semver.IsValid("v1.0.0"), strings.TrimSpace(" ok "), viaDependency(), direct())
}
"""


def setup(root: Path) -> None:
    fixture(root)
    (root / "provider").mkdir()
    (root / "provider/go.mod").write_text("module example.local/provider\n\ngo 1.26.0\n")
    for path, text in ((DEP, BLUE), ("go.mod", MOD), ("go.sum", SUM), (CALLER, PROGRAM)):
        (root / path).write_text(text)


def run(base: Path, helper: Path) -> None:
    root = base / "live"
    setup(root)
    goos, arch, version = subprocess.check_output(
        ["go", "env", "GOOS", "GOARCH", "GOVERSION"], text=True
    ).splitlines()
    print(goos, arch, version)
    request = json.dumps(dict(Root=str(root), Build=dict(GOOS=goos, GOARCH=arch, Tags=[])))

    def describe(replacement: str) -> str:
        start = monotonic()
        output = subprocess.check_output([helper, "--describe"], input=request, text=True)
        build = json.loads(output)
        assert "Gap" not in build, build
        assert build["Compiler"] == version and set(build["Packages"]) == {
            MODULE,
            MODULE + "/service",
        }
        deps = build["Dependencies"]
        assert deps["strings"] == "" and deps["golang.org/x/mod/semver"] == "golang.org/x/mod"
        modules = build["Modules"]
        assert modules["example.local/provider"]["Replacement"] == "./provider"
        cached = modules["golang.org/x/mod"]
        assert cached["Version"] == "v0.41.0" and cached["ReplacementVersion"] == replacement
        print("load", replacement or "base", elapsed(start), len(deps))
        return output

    def save(name: str, text: str) -> float:
        temp = root / "save.tmp"
        temp.write_text(text)
        temp.replace(root / name)
        return monotonic()

    original = describe("")
    save("go.mod", SWITCHED)
    changed = describe("v0.43.0")
    save("go.mod", MOD)

    def inputs() -> tuple[str, dict[str, bytes]]:
        data = {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*")
            if p.name in ("go.mod", "go.sum") or p.suffix == ".go"
        }
        return (changed if data["go.mod"] == SWITCHED.encode() else original), data

    producer = GoProducer(helper)
    late: list[Snapshot] = []
    race = Event()

    def produce(
        snap: Snapshot, data: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        batch = producer(snap, data, cancel)
        if race.is_set() and not late:
            late.append(snap)
            save("go.mod", MOD)
        return batch

    host = SemanticWorkspace(
        root, provider="go/packages", version=version, inputs=inputs, produce=produce
    )
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        ids = {
            s.name: symbol_handle(s.id)
            for s in reads.list_symbols_for_file(CALLER)
            if s.signature and s.signature.startswith("func ")
        }
        for filename in (DEP, FACTORY):
            ids[filename] = next(
                symbol_handle(s.id)
                for s in reads.list_symbols_for_file(filename)
                if s.name == "Make"
            )
        for s in reads.list_symbols_for_file(METHODS):
            for name in ("Blue", "Green", "Unrelated"):
                if s.name == "Run" and name in (s.signature or ""):
                    ids[name] = symbol_handle(s.id)

    def path(start: str, end: str, via: str | None = None) -> str:
        names = [start, via, end] if via else [start, end]
        req = InspectRequest(tuple(ids[k] for k in names), mode="path")
        wire = json.loads(inspect_backend_path(index, req, workspace_root=root, workspace=host))
        if wire["status"] == "found":
            assert [n["h"] for n in wire["nodes"]] == list(req.symbols)
        return str(wire["status"])

    def visible(receiver: str) -> bool:
        req = InspectRequest((ids[DEP],), focus="source")
        reply = json.loads(inspect_symbols(index, req, workspace_root=root))
        return bool(reply["symbols"] and f"Make() svc.{receiver}" in reply["symbols"][0]["sig"])

    def check(label: str, start: float, receiver: str) -> Snapshot:
        source_ms = path_ms = None
        while monotonic() - start < 20:
            if source_ms is None and visible(receiver):
                source_ms = elapsed(start)
            if path_ms is None and path("main", receiver, "viaDependency") == "found":
                path_ms = elapsed(start)
            if source_ms is not None and path_ms is not None:
                break
            sleep(0.01)
        else:
            raise TimeoutError((label, source_ms, path_ms, host.error))
        print(label, source_ms, path_ms, flush=True)
        assert path("direct", FACTORY) == "found" and path("direct", "Blue") == "found"
        for caller, end in (
            ("main", "IsValid"),
            ("viaDependency", DEP),
            ("viaDependency", FACTORY),
            ("viaDependency", "Unrelated"),
            ("viaDependency", "Blue" if receiver == "Green" else "Green"),
        ):
            assert path(caller, end) == "not-found"
        calls = host.calls()
        assert calls and dict(calls.excluded) == {"unavailable": 3} and len(calls.outgoing) == 5
        assert calls.snapshot.build == inputs()[0] and (root / CALLER).read_text() == PROGRAM
        return calls.snapshot

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch():
            first = check("initial", monotonic(), "Blue")
            start = save(DEP, GREEN)
            assert host.current() != first
            check("dependency edit", start, "Green")
            check("dependency revert", save(DEP, BLUE), "Blue")
            check("module replacement", save("go.mod", SWITCHED), "Blue")
            race.set()
            host.invalidate()
            check("late reply", monotonic(), "Blue")
            assert late[0].build == changed and host.current() != late[0]
            for filename, bad, good in (
                ("go.mod", MOD.replace("v0.41.0", "v0.999.0"), MOD),
                (DEP, BLUE.replace("Blue", "Missing"), BLUE),
            ):
                save(filename, bad)
                assert host.current() is None
                deadline = monotonic() + 15
                while not host.error or not visible("Blue" if filename == "go.mod" else "Missing"):
                    assert monotonic() < deadline and host.current() is None
                    sleep(0.02)
                assert path("direct", "Blue") == "unavailable"
                print(filename, host.error)
                final = check("restored", save(filename, good), "Blue")
            published = host.calls()
        assert host.current() is None
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    graph = verify(root)
    data = inputs()[1]
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "clean")):
        assert not index_workspace(root, force=True).failed_files
        assert graph == verify(root) and describe("") == original
        fresh = producer(final, data, Event())
        assert published and published.collect(final, fresh) == published
    print("Clean parity")

    for name in ("go.sum", "provider/go.mod", DEP):
        save(name, data[name].decode() + "\n")
        try:
            producer(final, data, Event())
        except ValueError as exc:
            assert str(exc) == "Incomplete or changed Go package"
        else:
            raise AssertionError(f"Stale dependency accepted after editing {name}")
        save(name, data[name].decode())
    print("Rejected stale dependency inputs")

    control = base / "compiler"
    setup(control)
    for mod, dep, expected in ((MOD, BLUE, "11"), (MOD, GREEN, "22"), (SWITCHED, BLUE, "11")):
        (control / "go.mod").write_text(mod)
        (control / DEP).write_text(dep)
        result = subprocess.check_output(
            ["go", "run", "-mod=readonly", "."], cwd=control, stderr=subprocess.STDOUT, text=True
        )
        assert result.strip() == f"true ok {expected} 11", result
        print("compiler", result.strip())


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_WATCH_EVENTS="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            GOWORK="off",
            GOTOOLCHAIN="local",
            GOENV="off",
            GOFLAGS="",
            GOPROXY="off",
            GOSUMDB="off",
            GONOPROXY="none",
            CGO_ENABLED="0",
        ):
            run(base, Path(sys.argv[1]).resolve())
