"""Direct Roslyn points across factory edits under the shared structural watcher."""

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
from research.navigation.evidence09 import CALLER, LIBRARY
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_target, inspect_symbols
from synapse.core.semantics import CallBatch, Evidence, RoslynPoint, Snapshot
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path


def alternatives(root: Path, dotnet: Path, helper: Path, version: str) -> None:
    file = "src/Use.cs"
    data = {
        "lib.cs": b"""interface I { int Go(int i); }
class A : I { public int Go(int i) => 1; }
class B : I { public int Go(int i) => 2; }
class C { public int Go(int i) => 0; public void F(string s) {} public void F(int[] ns) {} }""",
        file: "class Use { void Call(I x,C y){ /* 🌍 */ x.Go(1); y.F(null); } }".encode(),
    }
    snap = Snapshot.capture(
        root,
        data,
        provider="Roslyn",
        version=version,
        build="net11.0/corelib",
        generation="control",
    )
    for text, roles in (
        (b"Go", ["declaration", "candidate", "candidate"]),
        (b"F(", ["alternative", "alternative"]),
        (b"x.Go", []),
        (b"o(1", []),
    ):
        offset = data[file].index(text)
        batch = RoslynPoint(dotnet, helper, file, offset)(snap, data, Event())
        facts = batch[file, offset]
        assert [f.role for f in facts] == roles
        assert not CallBatch.collect(snap, batch).outgoing
        if text == b"Go":
            assert [f.symbol for f in facts] == ["I.Go(int)", "A.Go(int)", "B.Go(int)"]


def run(root: Path, dotnet: Path, helper: Path) -> None:
    version = subprocess.check_output([dotnet, helper, "--version"], text=True).strip()
    print(version)
    root.mkdir()
    caller, factory = root / "Demo.cs", root / "Factory.cs"
    caller.write_text(CALLER)
    factory.write_text(LIBRARY)
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        create = next(s for s in reads.list_symbols_for_file(factory.name) if s.name == "Create")
    source = InspectRequest((symbol_handle(create.id),), focus="source")
    raw = caller.read_bytes()
    first, second = raw.index(b"Run"), raw.rindex(b"Run")
    point = RoslynPoint(dotnet, helper, caller.name, first)

    def inputs() -> tuple[str, dict[str, bytes]]:
        return "net11.0/corelib", {p.name: p.read_bytes() for p in (caller, factory)}

    late: list[Evidence] = []
    delay = Event()

    def produce(
        snap: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        result = point(snap, sources, cancel)
        if delay.is_set() and not late:
            late.extend(result[caller.name, first])
            # Change a dependency between receiving and publishing the real reply.
            save("IService")
        return result

    def save(owner: str) -> None:
        temp = root / "save.tmp"
        temp.write_text(LIBRARY.replace("IService Create", f"{owner} Create"))
        temp.replace(factory)

    host = SemanticWorkspace(
        root, provider="Roslyn", version=version, inputs=inputs, produce=produce
    )

    def opened(fact: Evidence) -> str | None:
        binding, reply = inspect_backend_target(
            index, (fact,), workspace_root=root, current=host.current
        )
        if reply is None:
            assert binding.gap in ("stale", "unavailable"), binding
            return None
        symbol = json.loads(reply)["symbols"][0]
        assert symbol["h"] == binding.handle and binding.role == fact.role
        assert binding.call_site is None and binding.owner_handle is None
        return str(symbol["sig"])

    def check(owner: str, start: float) -> tuple[Evidence, ...]:
        source_ms = None
        target_ms = None
        while monotonic() - start < 30:
            assert not host.error, host.error
            if source_ms is None:
                reply = inspect_symbols(index, source, workspace_root=root)
                if f"static {owner} Create" in json.loads(reply)["symbols"][0]["sig"]:
                    source_ms = round((monotonic() - start) * 1000, 1)
            facts = host.at(caller.name, first)
            if facts and target_ms is None and (sig := opened(facts[0])):
                assert facts[0].symbol == f"{owner}.Run(int)" and "Run(int x)" in sig
                target_ms = round((monotonic() - start) * 1000, 1)
            if source_ms is not None and target_ms is not None:
                break
            sleep(0.01)
        else:
            raise TimeoutError("Factory or target refresh")
        print(dict(owner=owner, source_ms=source_ms, target_ms=target_ms), flush=True)
        snap = host.current()
        calls = host.calls()
        assert snap and calls and not calls.outgoing and not calls.incoming
        assert not host.at(caller.name, second)
        other = replace(point, offset=second)(snap, inputs()[1], Event())
        current = (
            host.at(caller.name, first - 2)
            + facts
            + other[caller.name, second - 2]
            + other[caller.name, second]
        )
        expected = [("type", owner), ("declaration", f"{owner}.Run(int)")]
        if owner == "IService":
            expected.append(("candidate", "Service.Run(int)"))
        expected.extend([("type", "Service"), ("declaration", "Service.Run(string)")])
        assert [(f.role, f.symbol) for f in current] == expected
        for fact in current:
            assert fact.snapshot == snap and opened(fact)
            assert fact.site.original == (fact.site.start - 2, fact.site.end - 2)
        assert "Run(string s)" in (opened(current[-1]) or "")
        return current

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch():
            previous = check("IService", monotonic())
            for owner in ("Service", "IService", "Service"):
                save(owner)
                start = monotonic()
                assert host.current() is None
                current = check(owner, start)
                assert previous[0].snapshot != current[0].snapshot
                assert all(opened(fact) is None for fact in previous)
                previous = current
            delay.set()
            host.invalidate()
            print("Late reply control")
            check("IService", monotonic())
            assert late[0].symbol == "Service.Run(int)" and opened(late[0]) is None
        assert host.current() is None
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    graph = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(root.parent / "clean")):
        assert not index_workspace(root, force=True).failed_files
        assert verify(root) == graph
    print("Clean parity")
    alternatives(root, dotnet, helper, version)
    print("Candidate and ambiguity controls passed")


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
            run(base / "project", Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
