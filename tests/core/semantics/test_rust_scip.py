"""An offline provider may open a declaration but cannot mutate structural navigation."""

import json
import sys
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep
from typing import Any

import pytest

from synapse.core.index import SymbolIndex, hash_source, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_target, inspect_symbols
from synapse.core.semantics import (
    BatchManifest,
    CallBatch,
    Evidence,
    Location,
    Snapshot,
    load_rust_scip,
    rust_call,
)
from synapse.core.watch import ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

FILE = "lib.rs"
RAW = "fn foo() { foo(); }\r\nfn other() {}\r\nfn run() { /* 🌍 */ foo(); }\r\n".encode()
SOURCES = {FILE: RAW, "dep.rs": b"pub const N: u8 = 1;"}
START = RAW.rindex(b"foo")
COL = START - RAW.rindex(b"\n", 0, START) - 1


def snapshot(root: Path) -> Snapshot:
    return Snapshot.capture(
        root,
        SOURCES,
        provider="rust-analyzer",
        version="fixture",
        build="host/default",
        generation="1",
    )


def document(snap: Snapshot) -> dict[str, Any]:
    return dict(
        metadata=dict(
            toolInfo=dict(name=snap.provider, version=snap.version),
            projectRoot=snap.root.as_uri(),
            textDocumentEncoding="UTF8",
        ),
        documents=[
            dict(
                relativePath=FILE,
                language="rust",
                positionEncoding="UTF8CodeUnitOffsetFromLineStart",
                occurrences=[
                    dict(symbol="foo().", range=[2, COL, 2, COL + 3]),
                    dict(symbol="foo().", symbolRoles=1, range=[0, 3, 6]),
                ],
            )
        ],
    )


def decode(snap: Snapshot, doc: dict[str, Any]) -> tuple[Evidence, ...]:
    raw = json.dumps(doc).encode()
    return load_rust_scip(raw, BatchManifest(snap, hash_source(raw)), sources=SOURCES)[FILE, START]


@pytest.fixture
def project(tmp_path: Path) -> tuple[SymbolIndex, Evidence]:
    root = tmp_path / "crate"
    root.mkdir()
    for file, raw in SOURCES.items():
        (root / file).write_bytes(raw)
    assert not index_workspace(root).failed_files
    snap = snapshot(root)
    (fact,) = decode(snap, document(snap))
    return SymbolIndex(db_path(root), read_only=True), fact


def test_location_only(project: tuple[SymbolIndex, Evidence]) -> None:
    index, fact = project
    root = fact.snapshot.root
    with index.read_session() as reads:
        handles = {s.name: symbol_handle(s.id) for s in reads.list_symbols_for_file(FILE)}
    path = InspectRequest((handles["run"], handles["foo"]), mode="path")
    before = inspect_symbols(index, path, workspace_root=root)
    assert fact.site == Location(FILE, START, START + 3, (2, COL, 2, COL + 3))
    assert fact.targets == (Location(FILE, 3, 6, (0, 3, 6)),)
    binding, reply = inspect_backend_target(
        index, (fact,), workspace_root=root, current=lambda: fact.snapshot, token_budget=600
    )
    assert binding.handle == handles["foo"] and binding.gap == "unverified-site"
    assert reply and len(reply) <= 2400
    assert json.loads(reply)["symbols"][0]["h"] == handles["foo"]
    assert inspect_symbols(index, path, workspace_root=root) == before


def test_call_requires_one_matching_edge_and_owner(project: tuple[SymbolIndex, Evidence]) -> None:
    index, fact = project
    snap = fact.snapshot
    start = RAW.index(b"run")
    owner = Location(FILE, start, start + 3, ())
    edge = (replace(fact.site, original=()), fact.targets[0])
    call = rust_call(fact, snap, SOURCES, owner=owner, outgoing=[edge], inactive=[])
    with index.read_session() as reads:
        handles = {s.name: symbol_handle(s.id) for s in reads.list_symbols_for_file(FILE)}
    path = InspectRequest((handles["run"], handles["foo"]), mode="path")
    before = inspect_symbols(index, path, workspace_root=snap.root)
    binding, reply = inspect_backend_target(
        index, (call,), workspace_root=snap.root, current=lambda: snap
    )
    assert binding.role == "call" and binding.gap is None and reply
    assert (binding.owner_handle, binding.handle) == (handles["run"], handles["foo"])
    assert inspect_symbols(index, path, workspace_root=snap.root) == before
    for edges, caller, inactive in (
        ([], owner, []),
        ([edge, edge], owner, []),
        ([edge], None, []),
        ([edge], edge[1], []),
        ([(fact.site, None)], owner, []),
        ([(fact.site, owner)], owner, []),
        ([edge], owner, [fact.site]),
    ):
        assert (
            rust_call(fact, snap, SOURCES, owner=caller, outgoing=edges, inactive=inactive) == fact
        )
    with pytest.raises(ValueError, match="snapshot"):
        rust_call(
            fact, replace(snap, build="other"), SOURCES, owner=owner, outgoing=[edge], inactive=[]
        )


def test_inactive_never_opens_a_target(project: tuple[SymbolIndex, Evidence]) -> None:
    index, fact = project
    snap = fact.snapshot
    inactive = rust_call(fact, snap, SOURCES, owner=None, outgoing=[], inactive=[fact.site])
    assert not inactive.targets
    for latest, gap in ((snap, "inactive-site"), (None, "stale")):
        revisions = iter((snap, latest))
        binding, reply = inspect_backend_target(
            index, (inactive,), workspace_root=snap.root, current=revisions.__next__
        )
        assert binding.gap == gap and binding.handle is None and reply is None
    (snap.root / FILE).write_bytes(RAW + b"\n")
    stale, _ = inspect_backend_target(
        index, (inactive,), workspace_root=snap.root, current=lambda: snap
    )
    assert stale.gap == "stale"


@pytest.mark.parametrize(
    ("code", "expression", "role"),
    [
        (b"mod m { pub fn foo() {} } fn run(){ m::foo(); }", b"m::foo", "call"),
        (b"fn foo() {} fn run(){ let f = || foo(); }", b"foo", "reference"),
        (b"fn foo() {} fn run(){ fn nested(){ foo(); } }", b"foo", "reference"),
        (b"fn foo() {} fn run(){ let f = foo; }", b"foo", "reference"),
        (b"trait T { fn foo(&self); } fn run(t: &dyn T){ t.foo(); }", b"foo", "declaration"),
        (b"trait T { fn foo(&self) {} } fn run<X: T>(x: X){ x.foo(); }", b"foo", "declaration"),
        (b'extern "C" { fn foo(); } unsafe fn run(){ foo(); }', b"foo", "reference"),
        (b"impl T for S { fn foo(&self) {} } fn run(t: S){ t.foo(); }", b"foo", "candidate"),
    ],
)
def test_rust_call_shape(tmp_path: Path, code: bytes, expression: bytes, role: str) -> None:
    sources = {FILE: code}
    snap = Snapshot.capture(
        tmp_path, sources, provider="rust-analyzer", version="fixture", build="host", generation="1"
    )

    def token(start: int) -> Location:
        return Location(FILE, start, start + 3, ())

    target, site, owner = (
        token(code.index(b"foo")),
        token(code.rindex(b"foo")),
        token(code.index(b"run")),
    )
    fact = Evidence(snap, site, "reference", "foo", (target,))
    use = replace(site, start=code.rindex(expression))
    result = rust_call(fact, snap, sources, owner=owner, outgoing=[(use, target)], inactive=[])
    assert result.role == role
    assert (result.owner == owner) == (role == "call")
    if role in ("declaration", "candidate"):
        calls = CallBatch.collect(snap, {(FILE, site.start): (result,)})
        assert not calls.incoming and not calls.outgoing
        assert dict(calls.excluded) == {role: 1}
        assert rust_call(fact, snap, sources, owner=owner, outgoing=[], inactive=[]) == fact
        assert (
            rust_call(fact, snap, sources, owner=owner, outgoing=[(use, owner)], inactive=[])
            == fact
        )


def test_missing_ambiguous_and_conflicting(project: tuple[SymbolIndex, Evidence]) -> None:
    index, fact = project
    snap = fact.snapshot
    doc = document(snap)
    occurrences = doc["documents"][0]["occurrences"]
    occurrences.append(occurrences[1])
    other = RAW.index(b"other")
    recurse = RAW.index(b"foo", 6)
    for facts, gap in (
        ((), "unavailable"),
        ((fact, fact), "ambiguous"),
        (decode(snap, doc), "ambiguous"),
        ((replace(fact, targets=()),), "unavailable"),
        ((replace(fact, targets=(Location(FILE, recurse, recurse + 3, ()),)),), "invalid"),
        ((replace(fact, targets=(Location(FILE, other, other + 5, ()),)),), "conflict"),
    ):
        result, reply = inspect_backend_target(
            index, facts, workspace_root=snap.root, current=lambda: snap
        )
        assert result.gap == gap and result.handle is None and reply is None


def test_dependency_change_and_late_reply(project: tuple[SymbolIndex, Evidence]) -> None:
    index, fact = project
    snap = fact.snapshot
    dep = snap.root / "dep.rs"
    dep.write_bytes(b"pub const N: u8 = 2;")
    updated = Snapshot.capture(
        snap.root,
        SOURCES | {"dep.rs": dep.read_bytes()},
        provider=snap.provider,
        version=snap.version,
        build=snap.build,
        generation=snap.generation,
    )
    for changed in (
        None,
        updated,
        replace(snap, build="wasm"),
        replace(snap, generation="2"),
        replace(snap, version="new"),
    ):
        for first in (changed, snap):
            revisions = iter([first, changed])
            result, reply = inspect_backend_target(
                index, (fact,), workspace_root=snap.root, current=revisions.__next__
            )
            assert result.gap == "stale" and reply is None


def test_structural_edit_does_not_wait(project: tuple[SymbolIndex, Evidence]) -> None:
    index, fact = project
    snap = fact.snapshot
    with index.read_session() as reads:
        handle = symbol_handle(
            next(s for s in reads.list_symbols_for_file(FILE) if s.name == "foo").id
        )
    (snap.root / FILE).write_bytes(RAW.replace(b"foo();", b"let edited = 1;", 1))
    for indexed in (False, True):
        if indexed:
            assert not index_workspace(snap.root).failed_files
        binding, reply = inspect_backend_target(
            index, (fact,), workspace_root=snap.root, current=lambda: snap
        )
        assert binding.gap == "stale" and reply is None
    raw = inspect_symbols(
        index, InspectRequest((handle,), focus="source"), workspace_root=snap.root
    )
    assert "let edited = 1;" in raw


@pytest.mark.parametrize(
    "coords", [[2, -1, 1], [2, 14, 15], [2, COL, COL - 1], [0, 0, 500], [True, 1, 2], [5, 0, 3]]
)
def test_reject_bad_offsets(tmp_path: Path, coords: list[int]) -> None:
    snap = snapshot(tmp_path)
    doc = document(snap)
    doc["documents"][0]["occurrences"][0]["range"] = coords
    with pytest.raises(ValueError):
        decode(snap, doc)


@pytest.mark.slow
@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="Unix watch host")
def test_watch_updates_without_new_export(
    project: tuple[SymbolIndex, Evidence], monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("watchfiles")
    monkeypatch.setenv("SYNAPSE_WATCH_EVENTS", "1")
    monkeypatch.setenv("SYNAPSE_SHARED_WATCH", "1")
    index, fact = project
    root = fact.snapshot.root
    binding, _ = inspect_backend_target(
        index, (fact,), workspace_root=root, current=lambda: fact.snapshot
    )
    assert binding.handle
    request = InspectRequest((binding.handle,), focus="source")
    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        edited = RAW.replace(b"foo();", b"let edited = 1;", 1)
        (root / "save.tmp").write_bytes(edited)
        (root / "save.tmp").replace(root / FILE)
        stale, reply = inspect_backend_target(
            index, (fact,), workspace_root=root, current=lambda: fact.snapshot
        )
        assert stale.gap == "stale" and reply is None
        deadline = monotonic() + 8
        while "let edited = 1;" not in inspect_symbols(index, request, workspace_root=root):
            assert monotonic() < deadline
            sleep(0.025)
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


def test_manifest_and_local_identity(tmp_path: Path) -> None:
    snap = snapshot(tmp_path)
    doc = document(snap)
    data = json.dumps(doc).encode()
    with pytest.raises(ValueError, match="digest"):
        load_rust_scip(data, BatchManifest(snap, "old"), sources=SOURCES)
    with pytest.raises(ValueError, match="snapshot"):
        load_rust_scip(
            data, BatchManifest(snap, hash_source(data)), sources=SOURCES | {"dep.rs": b"edit"}
        )
    with pytest.raises(ValueError, match="provider"):
        decode(replace(snap, version="other"), doc)
    source = doc["documents"][0]
    source["occurrences"][0]["symbol"] = "local 1"
    doc["documents"].append(
        source
        | dict(
            relativePath="dep.rs",
            occurrences=[dict(symbol="local 1", range=[0, 10, 11], symbolRoles=1)],
        )
    )
    assert decode(snap, doc)[0].targets == ()
    source["positionEncoding"] = "UTF16CodeUnitOffsetFromLineStart"
    with pytest.raises(ValueError, match="encoding"):
        decode(snap, doc)
