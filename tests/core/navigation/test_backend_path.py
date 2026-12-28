"""Live call paths pin both the structural index and one provider generation."""

import json
import os
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any

import pytest

from synapse.core.index import ReadProjections, SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.models import Relation
from synapse.core.navigation import InspectRequest, inspect_backend_path, inspect_symbols
from synapse.core.semantics import CallBatch, Evidence, Location, Snapshot
from synapse.core.watch import SemanticWorkspace
from synapse.core.workspace import db_path

FILE = "lib.rs"
RAW = b"fn run() { foo(); other(); }\nfn foo() { bar(); }\nfn bar() {}\nfn other() {}\n"
type Batch = dict[tuple[str, int], tuple[Evidence, ...]]


def location(name: bytes, *, definition: bool = False) -> Location:
    start = RAW.index(b"fn " + name) + 3 if definition else RAW.index(name)
    return Location(FILE, start, start + len(name), ())


def calls(snap: Snapshot, case: str) -> Batch:
    def call(owner: bytes, name: bytes) -> Evidence:
        return Evidence(
            snap,
            location(name),
            "call",
            name.decode(),
            (location(name, definition=True),),
            location(owner, definition=True),
        )

    first = call(b"run", b"foo")
    other = call(b"run", b"other")
    last = call(b"foo", b"bar")
    variants = {
        "missing": (),
        "ambiguous": (last, last),
        "inactive": (replace(last, role="inactive", targets=(), owner=None),),
        "candidate": (replace(last, role="candidate", owner=None),),
        "reference": (replace(last, role="reference", owner=None),),
        "conflict": (replace(last, targets=other.targets),),
        "targetless": (replace(last, targets=()),),
        "mixed": (replace(last, snapshot=replace(snap, generation="old")),),
    }
    return {
        (FILE, first.site.start): (first,),
        (FILE, other.site.start): (other,),
        (FILE, last.site.start): variants.get(case, (last,)),
    }


def setup_project(
    root: Path, case: str = "valid"
) -> tuple[SymbolIndex, SemanticWorkspace, InspectRequest]:
    (root / FILE).write_bytes(RAW)
    (root / "dep.rs").write_text("pub const V: u8 = 0;")
    (root / "build").write_text("host")
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        handles = {s.name: symbol_handle(s.id) for s in reads.list_symbols_for_file(FILE)}

    def inputs() -> tuple[str, dict[str, bytes]]:
        return (root / "build").read_text(), {p.name: p.read_bytes() for p in root.glob("*.rs")}

    def produce(snap: Snapshot, data: Mapping[str, bytes], cancel: Event) -> Batch:
        if snap.build == "pending":
            assert cancel.wait(5)
        return calls(snap, case)

    host = SemanticWorkspace(
        root,
        provider="fixture",
        version="1",
        inputs=inputs,
        produce=produce,
        path_languages=("rust",),
    )
    return index, host, InspectRequest((handles["run"], handles["bar"]), mode="path")


def ready(host: SemanticWorkspace) -> None:
    deadline = monotonic() + 5
    while host.calls() is None and not host.error:
        assert monotonic() < deadline
        sleep(0.01)


def assert_path_source(path: dict[str, Any]) -> None:
    assert path["status"] == "found" and path["hops"]
    if os.name == "posix":
        assert path["src"]
    else:
        assert path["src"] == []
        assert all(hop["source_rejected"] == "unsupported-platform" for hop in path["hops"])


def test_build_membership_uses_the_published_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        "active.go": b"package p\nfunc A(){}\nfunc B(){}\n",
        "off.go": b"package p\nfunc X(){ Y() }\nfunc Y(){}\n",
    }
    for name, body in files.items():
        (tmp_path / name).write_bytes(body)
    assert not index_workspace(tmp_path).failed_files
    index = SymbolIndex(db_path(tmp_path), read_only=True)
    with index.read_session() as reads:
        ids = {
            s.name: symbol_handle(s.id) for name in files for s in reads.list_symbols_for_file(name)
        }
    host = SemanticWorkspace(
        tmp_path,
        provider="fixture",
        version="1",
        inputs=lambda: ("test", files),
        produce=lambda *_: ({}, frozenset({"active.go"})),
        path_languages=("go",),
    )

    def path(*names: str) -> dict[str, Any]:
        req = InspectRequest(tuple(ids.get(n, n) for n in names), mode="path", focus="source")
        page: dict[str, Any] = json.loads(
            inspect_symbols(index, req, workspace_root=tmp_path, workspace=host)
        )
        return page

    with host.watch(events=False):
        ready(host)
        published = host.calls()
        assert published is not None
        assert path("A", "B")["status"] == "not-found"
        assert path("X", "X")["status"] == "same-symbol"
        assert path("X", "s_" + "Z" * 22)["status"] == "unknown-symbol"
        for names, roles in (
            (("X", "B"), ["start"]),
            (("A", "X", "B"), ["via"]),
            (("A", "Y"), ["end"]),
            (("X", "Y"), ["start", "end"]),
        ):
            result = path(*names)
            assert result["status"] == "outside-build" and not result["payload_complete"]
            assert not {"src", "nodes", "hops"}.intersection(result)
            coverage = result["coverage"]
            assert coverage["outside_build"] == roles and coverage["visited"] == 0
            assert coverage["generation"] == published.snapshot.generation
            assert not coverage["exhaustive"]

        def invalidate_after_capture() -> CallBatch:
            host.invalidate()
            return published

        monkeypatch.setattr(host, "calls", invalidate_after_capture)
        stale = path("X", "Y")
        assert stale["status"] == "stale"
        assert "outside_build" not in stale["coverage"] and "generation" not in stale["coverage"]


def test_scoped_path_checks_every_language(tmp_path: Path) -> None:
    sources = {
        "main.ts": b"function entry() { view() }",
        "view.tsx": b"function view() { leaf() }\nfunction leaf() {}",
    }
    for name, body in sources.items():
        (tmp_path / name).write_bytes(body)
    (tmp_path / "other.py").write_text("def one(): two()\ndef two(): pass\n")
    assert not index_workspace(tmp_path).failed_files
    index = SymbolIndex(db_path(tmp_path), read_only=True)
    with index.read_session() as reads:
        handles = {
            s.name: symbol_handle(s.id)
            for name in (*sources, "other.py")
            for s in reads.list_symbols_for_file(name)
        }
    host = SemanticWorkspace(
        tmp_path,
        provider="fixture",
        version="1",
        inputs=lambda: ("test", sources),
        produce=lambda *_: {},
        path_languages=("typescript", "tsx"),
    )

    def path(*names: str) -> dict[str, Any]:
        req = InspectRequest(tuple(handles[name] for name in names), mode="path")
        result: dict[str, Any] = json.loads(
            inspect_symbols(index, req, workspace_root=tmp_path, workspace=host)
        )
        return result

    with host.watch(events=False):
        ready(host)
        for names in [("entry", "view"), ("view", "leaf"), ("entry", "view", "leaf")]:
            result = path(*names)
            assert result["status"] == "not-found"
            assert result["coverage"]["provider"] == "fixture"
        assert path("entry", "one", "leaf")["status"] == "unavailable"
        assert path("view", "two")["status"] == "unavailable"
        assert path("one", "two")["coverage"]["scope"] == "indexed-exact-scoped-calls"


def test_live_path_preserves_structure_and_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index, host, req = setup_project(tmp_path)
    original = inspect_symbols(index, req, workspace_root=tmp_path)
    assert json.loads(original)["status"] == "found"

    def read(request: InspectRequest) -> dict[str, Any]:
        wire = inspect_backend_path(index, request, workspace_root=tmp_path, workspace=host)
        assert len(wire) <= 4 * request.token_budget
        data: dict[str, Any] = json.loads(wire)
        return data

    assert read(req)["status"] == "unavailable"
    with host.watch(events=False):
        ready(host)
        reply = read(req)
        assert reply["status"] == "found" and reply == read(req)
        assert reply["coverage"]["provider"] == "fixture"
        assert not reply["coverage"]["exhaustive"]
        assert [(h["line"], h["column"]) for h in reply["hops"]] == [(1, 12), (2, 12)]
        assert all(h["res"] == "backend" and "conf" not in h for h in reply["hops"])
        via = tuple(n["h"] for n in reply["nodes"])
        detailed = read(replace(req, symbols=via, focus="source", token_budget=500))
        assert_path_source(detailed)
        assert read(replace(req, symbols=req.symbols[::-1]))["status"] == "not-found"
        with monkeypatch.context() as scoped:
            scoped.setattr("synapse.core.navigation.call_path.MAX_ROWS", 1)
            scoped.setattr("synapse.core.navigation.call_path.MAX_OUTGOING_SCAN", 1)
            assert "fanout" in read(req)["coverage"]["limits_hit"]
        (tmp_path / "build").write_text("pending")
        assert read(req)["status"] == "unavailable"
        assert inspect_symbols(index, req, workspace_root=tmp_path) == original
        (tmp_path / "build").write_text("restored")
        ready(host)
        assert read(req)["coverage"]["generation"] != reply["coverage"]["generation"]
    assert read(req)["status"] == "unavailable"
    assert inspect_symbols(index, req, workspace_root=tmp_path) == original


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "ambiguous",
        "inactive",
        "candidate",
        "reference",
        "conflict",
        "targetless",
        "mixed",
    ],
)
def test_no_fallback_through_excluded_hop(tmp_path: Path, case: str) -> None:
    index, host, req = setup_project(tmp_path, case)
    with host.watch(events=False):
        ready(host)
        data = json.loads(inspect_backend_path(index, req, workspace_root=tmp_path, workspace=host))
        assert "nodes" not in data and "hops" not in data
        assert data["status"] == ("unavailable" if case == "mixed" else "not-found")
        if case == "mixed":
            assert host.error == "Mismatched semantic batch"
        elif case == "conflict":
            # The reverse frontier at bar can stop before visiting foo's conflicting call.
            with index.read_session() as reads:
                foo = next(s for s in reads.list_symbols_for_file(FILE) if s.name == "foo")
            forward = replace(req, symbols=(foo.id, req.symbols[-1]))
            gap = inspect_backend_path(index, forward, workspace_root=tmp_path, workspace=host)
            assert json.loads(gap)["coverage"]["conflict"]
        else:
            assert data["coverage"]["excluded_sites"]
        assert json.loads(inspect_symbols(index, req, workspace_root=tmp_path))["status"] == "found"


@pytest.mark.parametrize("change", ["build", "dep.rs"])
def test_changed_during_traversal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    index, host, req = setup_project(tmp_path)
    original = ReadProjections.reference_at
    changed = Event()

    def race(reads: ReadProjections, file_path: str, line: int, column: int) -> Relation | None:
        site = original(reads, file_path, line, column)
        if not changed.is_set():
            changed.set()
            (tmp_path / change).write_text("other" if change == "build" else "pub const V: u8 = 1;")
        return site

    with host.watch(events=False):
        ready(host)
        before = host.current()
        monkeypatch.setattr(ReadProjections, "reference_at", race)
        req = replace(req, focus="source")
        reply = json.loads(
            inspect_backend_path(index, req, workspace_root=tmp_path, workspace=host)
        )
        assert changed.is_set() and reply["status"] == "stale"
        assert not {"src", "nodes", "hops"}.intersection(reply)
        ready(host)
        assert host.current() != before
        fresh = json.loads(
            inspect_backend_path(index, req, workspace_root=tmp_path, workspace=host)
        )
        assert_path_source(fresh)


def test_backend_published_before_structural_refresh(tmp_path: Path) -> None:
    index, host, req = setup_project(tmp_path)
    (tmp_path / FILE).write_bytes(RAW + b"// edited\n")
    with host.watch(events=False):
        ready(host)
        generation = host.current()
        page = json.loads(inspect_backend_path(index, req, workspace_root=tmp_path, workspace=host))
        assert page["status"] == "stale" and not page["payload_complete"]
        assert not {"src", "nodes", "hops"}.intersection(page)
        assert not index_workspace(tmp_path).failed_files
        fresh = json.loads(
            inspect_backend_path(index, req, workspace_root=tmp_path, workspace=host)
        )
        assert fresh["status"] == "found" and host.current() == generation


def test_sibling_go_projects_bind_by_file_and_revoke_independently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from synapse.core.navigation import definition_languages, inspect_call_use
    from synapse.core.watch import PathOwners

    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    source = b"package sample\nfunc Start() { Via() }\nfunc Via() { Finish() }\nfunc Finish() {}\n"

    def monitor(directory: str) -> SemanticWorkspace:
        file = f"{directory}/flow.go"
        (root / directory).mkdir()
        (root / file).write_bytes(source)

        def produce(snap: Snapshot, data: Mapping[str, bytes], cancel: Event) -> Batch:
            def location(name: bytes, declaration: bool) -> Location:
                start = source.index(b"func " + name) + 5 if declaration else source.index(name)
                return Location(file, start, start + len(name), ())

            batch: Batch = {}
            for caller, target in ((b"Start", b"Via"), (b"Via", b"Finish")):
                site = location(target, False)
                batch[file, site.start] = (
                    Evidence(
                        snap,
                        site,
                        "call",
                        target.decode(),
                        (location(target, True),),
                        location(caller, True),
                    ),
                )
            return batch

        return SemanticWorkspace(
            root,
            provider="go/packages",
            version="1",
            path_languages=("go",),
            inputs=lambda: ("build", {file: (root / file).read_bytes()}),
            produce=produce,
        )

    hosts = {name: monitor(name) for name in ("alpha", "beta")}
    group = PathOwners(root, {}, go_modules=hosts)
    assert definition_languages(group) == ("go",)
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        ids = {
            (name, s.name): symbol_handle(s.id)
            for name in hosts
            for s in reads.list_symbols_for_file(f"{name}/flow.go")
        }

    def path(start: str, via: str, end: str) -> dict[str, Any]:
        keys = (ids[start, "Start"], ids[via, "Via"], ids[end, "Finish"])
        req = InspectRequest(keys, mode="path")
        result: dict[str, Any] = json.loads(
            inspect_symbols(index, req, workspace_root=root, workspace=group)
        )
        return result

    with group.watch(events=False):
        for name, host in hosts.items():
            ready(host)
            hit = json.loads(inspect_call_use(index, group, ids[name, "Start"], 2, 16))
            assert hit["definition"]["h"] == ids[name, "Via"]
            assert path(name, name, name)["status"] == "found"
        for gap in (path("alpha", "alpha", "beta"), path("beta", "alpha", "beta")):
            assert gap["status"] == "unavailable" and "hops" not in gap
        before = path("beta", "beta", "beta")
        (root / "alpha/flow.go").unlink()
        assert path("alpha", "alpha", "alpha")["status"] == "unavailable"
        assert path("beta", "beta", "beta") == before
