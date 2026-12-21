"""Run a trusted local Go module through the shared watcher and evidence contract."""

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
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import (
    InspectRequest,
    inspect_backend_path,
    inspect_backend_target,
    inspect_symbols,
)
from synapse.core.semantics import Evidence, GoProducer, Snapshot
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

MODULE = "example.local/probe"
CALLER = "main.go"
FACTORY = "service/factory.go"
METHODS = "service/service.go"
NORMAL = "service/normal.go"
SPECIAL = "service/special.go"
FILES = {
    "go.mod": f"module {MODULE}\n\ngo 1.26.0\n",
    CALLER: """package main

import svc "example.local/probe/service"

func direct() int { /* 🌍 */ return svc.Make().Run() }
func dispatch(r svc.Runner) int { return r.Run() }
func tagged() int { return svc.Selected() }
func main() { println(direct(), dispatch(svc.Blue{}), tagged()) }
""",
    METHODS: """package service

type Runner interface { Run() int }
type Blue struct{}
type Green struct{}
type Unrelated struct{}
func (Blue) Run() int { return 11 }
func (Green) Run() int { return 22 }
func (Unrelated) Run() int { return 99 }
""",
    FACTORY: """package service

func Make() Blue { return Blue{} }
""",
    NORMAL: """//go:build !special

package service

func Selected() int { return 33 }
""",
    SPECIAL: """//go:build special

package service

func Selected() int { return 44 }
""",
}


def fixture(root: Path) -> None:
    (root / "service").mkdir(parents=True)
    for path, text in FILES.items():
        (root / path).write_text(text)


def elapsed(start: float) -> float:
    return round((monotonic() - start) * 1000, 1)


def run(base: Path, helper: Path) -> None:
    root = base / "live"
    fixture(root)
    goos, arch, version = subprocess.check_output(
        ["go", "env", "GOOS", "GOARCH", "GOVERSION"], text=True
    ).splitlines()
    assert subprocess.check_output([helper, "--version"], text=True).strip() == version
    print(version, goos, arch)

    def describe(tags: list[str]) -> str:
        start = monotonic()
        request = dict(Root=str(root), Build=dict(GOOS=goos, GOARCH=arch, Tags=tags))
        output = subprocess.check_output(
            [helper, "--describe"], input=json.dumps(request), text=True
        )
        graph = json.loads(output)["Packages"]
        assert graph[MODULE]["Imports"] == [MODULE + "/service"]
        assert graph[MODULE + "/service"]["Files"] == sorted(
            [FACTORY, METHODS, SPECIAL if tags else NORMAL]
        )
        print("load", tags, elapsed(start))
        return output

    normal, special = describe([]), describe(["special"])
    build = normal

    def inputs() -> tuple[str, dict[str, bytes]]:
        return build, {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*")
            if p.suffix == ".go" or p.name == "go.mod"
        }

    producer = GoProducer(helper)
    late: list[Snapshot] = []
    race = Event()

    def produce(
        snap: Snapshot, data: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        nonlocal build
        batch = producer(snap, data, cancel)
        if race.is_set() and not late:
            late.append(snap)
            build = normal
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
        for path in (NORMAL, SPECIAL, FACTORY):
            ids[path] = next(
                symbol_handle(s.id)
                for s in reads.list_symbols_for_file(path)
                if s.name in ("Make", "Selected")
            )
        for s in reads.list_symbols_for_file(METHODS):
            if s.name == "Run":
                key = next(
                    (k for k in ("Blue", "Green", "Unrelated") if k in (s.signature or "")),
                    "Runner",
                )
                ids[key] = symbol_handle(s.id)
    raw = FILES[CALLER].encode()

    def route(start: str, end: str, via: str | None = None) -> str:
        request = InspectRequest((ids[start], ids[end]), mode="path")
        wire = json.loads(inspect_backend_path(index, request, workspace_root=root, workspace=host))
        if wire["status"] == "found":
            nodes = [start, via, end] if via else [start, end]
            assert [n["h"] for n in wire["nodes"]] == [ids[k] for k in nodes]
        return str(wire["status"])

    def opened(fact: Evidence) -> str | None:
        binding, reply = inspect_backend_target(
            index, (fact,), workspace_root=root, current=host.current
        )
        if reply is None:
            assert binding.gap in ("stale", "unavailable"), binding
            return None
        assert binding.role == fact.role and bool(binding.call_site) == (fact.role == "call")
        return str(json.loads(reply)["symbols"][0]["h"])

    def visible(path: str, expected: str) -> bool:
        request = InspectRequest((ids[path],), focus="source")
        wire = json.loads(inspect_symbols(index, request, workspace_root=root))
        return bool(
            wire["symbols"] and expected in wire["symbols"][0].get("src", {}).get("text", "")
        )

    def check(label: str, start: float, receiver: str) -> Evidence:
        source_ms = path_ms = None
        while monotonic() - start < 20:
            if source_ms is None and visible(FACTORY, f"Make() {receiver}"):
                source_ms = elapsed(start)
            if (
                path_ms is None
                and route("main", receiver, "direct") == "found"
                and route("main", NORMAL if build == normal else SPECIAL, "tagged") == "found"
            ):
                path_ms = elapsed(start)
            if source_ms is not None and path_ms is not None:
                break
            sleep(0.01)
        else:
            raise TimeoutError((label, source_ms, path_ms, host.error))
        print(label, source_ms, path_ms, flush=True)
        selected, excluded = (NORMAL, SPECIAL) if build == normal else (SPECIAL, NORMAL)
        assert route("tagged", excluded) == "not-found"
        assert route("main", FACTORY, "direct") == "found"
        for name in ("Blue", "Green", "Unrelated", "Runner"):
            assert route("dispatch", name) == "not-found"
            if name != receiver:
                assert route("direct", name) == "not-found"
        calls = host.calls()
        assert calls and len(calls.outgoing) == 6 and dict(calls.excluded) == {"declaration": 1}
        for offset, target in (
            (raw.index(b"Make"), FACTORY),
            (raw.index(b"Selected"), selected),
            (raw.index(b"r.Run") + 2, "Runner"),
            (raw.index(b").Run") + 2, receiver),
        ):
            (fact,) = host.at(CALLER, offset)
            assert fact.snapshot.build == build and opened(fact) == ids[target]
            assert fact.role == ("declaration" if target == "Runner" else "call")
        assert (root / CALLER).read_bytes() == raw
        return fact

    def save(receiver: str) -> float:
        temp = root / "save.tmp"
        temp.write_text(FILES[FACTORY].replace("Blue", receiver))
        temp.replace(root / FACTORY)
        return monotonic()

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch():
            first = check("initial", monotonic(), "Blue")
            start = save("Green")
            assert opened(first) is None
            changed = check("factory", start, "Green")
            reverted = check("revert", save("Blue"), "Blue")
            assert opened(changed) is None
            start = monotonic()
            build = special
            assert opened(reverted) is None
            check("special", start, "Blue")
            race.set()
            host.invalidate()
            check("late", monotonic(), "Blue")
            assert late[0].build == special and host.current() != late[0]
            (root / FACTORY).unlink()
            assert host.current() is None
            deadline = monotonic() + 15
            while not host.error:
                assert monotonic() < deadline and host.current() is None
                sleep(0.02)
            assert route("main", "Blue", "direct") == "unavailable" and visible(
                "direct", "svc.Make()"
            )
            print("missing input", host.error)
            final = check("restored", save("Blue"), "Blue")
        assert host.current() is None
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    graph = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "clean")):
        assert not index_workspace(root, force=True).failed_files
        assert graph == verify(root) and describe([]) == normal
        fresh = producer(final.snapshot, inputs()[1], Event())
        assert fresh[CALLER, final.site.start] == (final,)
    print("Clean parity")

    # Keep the captured generation fixed while the helper sees different disk inputs.
    captured = inputs()[1]
    for path, text in (
        (FACTORY, FILES[FACTORY].replace("Blue", "Green")),
        ("service/new.go", "package service\n"),
    ):
        (root / path).write_text(text)
        try:
            producer(final.snapshot, captured, Event())
        except ValueError as exc:
            assert str(exc) == "Incomplete or changed Go package"
        else:
            raise AssertionError(f"Accepted a stale package after changing {path}")
        if path in captured:
            (root / path).write_bytes(captured[path])
        else:
            (root / path).unlink()
    print("Rejected changed and undeclared inputs")

    control = base / "compiler"
    fixture(control)
    for receiver, tags, expected in (
        ("Blue", "", "11 11 33"),
        ("Green", "", "22 11 33"),
        ("Blue", "special", "11 11 44"),
    ):
        (control / FACTORY).write_text(FILES[FACTORY].replace("Blue", receiver))
        result = subprocess.check_output(
            ["go", "run", f"-tags={tags}", "."], cwd=control, stderr=subprocess.STDOUT, text=True
        )
        assert result.strip() == expected, result
        print("compiler", receiver, tags, result.strip())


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
