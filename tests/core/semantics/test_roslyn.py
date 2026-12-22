"""Exercise point and call protocols without a .NET installation."""

import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

import pytest

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.semantics import (
    CallBatch,
    Evidence,
    Location,
    RoslynCalls,
    RoslynPoint,
    Snapshot,
    UnsupportedInputs,
    bind,
)
from synapse.core.watch import SemanticWorkspace
from synapse.core.workspace import db_path

FILE = "Use.cs"
SOURCES = {FILE: "/*🌍*/ x.M();".encode(), "Decl.cs": b"void M() {}"}
OFFSET = SOURCES[FILE].index(b"M")
BUILD = "net11.0/corelib"


def test_shared_block_requires_exact_roslyn_and_index_spans(tmp_path: Path) -> None:
    raw = b"""namespace Demo;
class C {
#if FEATURE_SPAN
    static int Run(System.ReadOnlySpan<char> x)
#else
    static int Run(string x)
#endif
    {
        return Pick(x);
    }
    static int Pick(System.ReadOnlySpan<char> x) => 11;
    static int Pick(string x) => 22;
}
"""
    (tmp_path / FILE).write_bytes(raw)
    assert not index_workspace(tmp_path).failed_files
    snap = Snapshot.capture(
        tmp_path, {FILE: raw}, provider="Roslyn", version="fixture", build=BUILD, generation="one"
    )

    def token(text: bytes, length: int) -> Location:
        start = raw.index(text)
        return Location(FILE, start, start + length, ())

    body = Location(FILE, raw.index(b"{\n        return"), raw.index(b"    }") + 5, ())
    fact = Evidence(
        snap,
        token(b"Pick(x)", 4),
        "call",
        "C.Pick(System.ReadOnlySpan<char>)",
        (token(b"Pick(System", 4),),
        token(b"Run(System", 3),
        body,
    )
    with SymbolIndex(db_path(tmp_path), read_only=True).read_session() as reads:
        symbols = {s.start_line: s for s in reads.list_symbols_for_file(FILE)}
        bound = bind(reads, fact, snap)
        assert bound.owner_handle == symbol_handle(symbols[4].id)
        assert bound.handle == symbol_handle(symbols[11].id)
        assert bound.call_site and bound.call_site.from_symbol_id == symbols[4].id
        assert bound.source_owner and (
            bound.source_owner.start_line,
            bound.source_owner.end_line,
        ) == (8, 10)
        row = reads.reference_at(FILE, 9, 16)
        assert row and row.from_symbol_id == symbols[6].id
        for wrong in (
            None,
            replace(body, start=body.start + 1),
            replace(body, end=body.end - 1),
            replace(body, file="Else.cs"),
            replace(body, end=len(raw) + 1),
        ):
            assert bind(reads, replace(fact, shared_body=wrong), snap).gap == "invalid"
        assert bind(reads, fact, replace(snap, generation="two")).gap == "stale"
        off = replace(
            fact,
            owner=token(b"Run(string", 3),
            targets=(token(b"Pick(string", 4),),
            shared_body=None,
        )
        other = bind(reads, off, snap)
        assert other.call_site and other.call_site.from_symbol_id == symbols[6].id
        assert other.source_owner is None and other.handle == symbol_handle(symbols[12].id)


def test_creation_refines_only_its_own_type(tmp_path: Path) -> None:
    raw = b"""namespace Demo;
class Token {
    public Token(string s) {}
    public Token(int i) {}
}
class Factory {
    static Token Make() => new Demo.Token(42);
}
"""
    other = b"namespace Other; class Token { public Token(int i) {} }"
    sources = {FILE: raw, "Other.cs": other}
    for file, data in sources.items():
        (tmp_path / file).write_bytes(data)
    assert not index_workspace(tmp_path).failed_files
    snapshot = Snapshot.capture(
        tmp_path, sources, provider="Roslyn", version="fixture", build=BUILD, generation="one"
    )
    site = raw.index(b"Token(42)")
    owner = raw.index(b"Make")
    target = raw.index(b"Token(int")
    fact = Evidence(
        snapshot,
        Location(FILE, site, site + 5, ()),
        "call",
        "Demo.Token.Token(int)",
        (Location(FILE, target, target + 5, ()),),
        Location(FILE, owner, owner + 4, ()),
    )
    with SymbolIndex(db_path(tmp_path), read_only=True).read_session() as reads:
        tokens = {s.start_line: s for s in reads.list_symbols_for_file(FILE) if s.name == "Token"}
        row = reads.reference_at(FILE, 7, site - raw.rfind(b"\n", 0, site))
        assert row and row.resolution == "exact" and row.to_symbol_id == tokens[2].id
        result = bind(reads, fact, snapshot)
        assert result.handle == symbol_handle(tokens[4].id)
        assert result.call_site and result.call_site.usage_kind == "object-creation"
        assert result.call_site.to_symbol_id == tokens[4].id
        wrong = other.index(b"Token(int")
        foreign = replace(fact, targets=(Location("Other.cs", wrong, wrong + 5, ()),))
        assert bind(reads, foreign, snapshot).gap == "conflict"
        cls = raw.index(b"Token")
        type_only = replace(fact, targets=(Location(FILE, cls, cls + 5, ()),))
        assert bind(reads, type_only, snapshot).gap == "invalid"


@pytest.fixture
def snap(tmp_path: Path) -> Snapshot:
    return Snapshot.capture(
        tmp_path, SOURCES, provider="Roslyn", version="fixture", build=BUILD, generation="1"
    )


@pytest.fixture
def point(tmp_path: Path) -> RoslynPoint:
    helper = tmp_path / "helper.py"
    helper.write_text("""
import sys, json
query = json.load(sys.stdin)
assert query["file"] == "Use.cs" and query["position"] == 9
assert query["sources"]["Use.cs"].encode()[11:12] == b"M"
site = dict(file="Use.cs", start=9, end=10)
target = dict(file="Decl.cs", start=5, end=6)
facts = [dict(site=site, role=r, display="M()", targets=[target])
         for r in ("declaration", "candidate")]
print(json.dumps(dict(provider="fixture", file="Use.cs", position=9, facts=facts)))
""")
    return RoslynPoint(Path(sys.executable), helper, FILE, OFFSET)


def test_roles_and_offsets(point: RoslynPoint, snap: Snapshot) -> None:
    result = point(snap, SOURCES, Event())
    declaration, candidate = result[FILE, OFFSET]
    assert (declaration.role, candidate.role) == ("declaration", "candidate")
    assert declaration.site.original == (9, 10)
    assert (declaration.site.start, declaration.site.end) == (OFFSET, OFFSET + 1)
    (target,) = declaration.targets
    assert SOURCES[target.file][target.start : target.end] == b"M"
    calls = CallBatch.collect(snap, result)
    assert not calls.incoming and not calls.outgoing


def test_project_identity_and_bom(point: RoslynPoint, tmp_path: Path) -> None:
    project = "App.csproj"
    sources = {f: b"\xef\xbb\xbf" + raw for f, raw in SOURCES.items()} | {project: b"<Project />"}
    sources["build/Options.props"] = "<Project />".encode("utf-16")
    build = dict(project=project, configuration="Debug", framework="net11.0", files=list(sources))
    snap = Snapshot.capture(
        tmp_path,
        sources,
        provider="Roslyn",
        version="fixture",
        build=json.dumps(build),
        generation="1",
    )
    query = replace(point, project=project, offset=OFFSET + 3)
    point.helper.write_text("""
import hashlib, json, sys
q = json.load(sys.stdin)
assert q["position"] == 9 and "App.csproj" in q["hashes"]
expected = hashlib.sha256("<Project />".encode("utf-16")).hexdigest()
assert q["hashes"]["build/Options.props"] == expected
fact = dict(role="declaration", display="M", site=dict(file="Use.cs", start=9, end=10),
            targets=[dict(file="Decl.cs", start=5, end=6)])
print(json.dumps(dict(provider="fixture", file="Use.cs", position=9,
                      facts=[fact], build=q["build"])))
""")
    (fact,) = query(snap, sources, Event())[FILE, OFFSET + 3]
    assert fact.site.original == (9, 10) and fact.targets[0].start == 8
    with pytest.raises(ValueError, match="Stale Roslyn inputs"):
        query(snap, sources | {"build/Options.props": b"<Project />"}, Event())
    with pytest.raises(ValueError, match="Invalid Roslyn project"):
        replace(query, project="Other.csproj")(snap, sources, Event())
    with pytest.raises(ValueError, match="Invalid Roslyn project"):
        query(
            replace(snap, build=json.dumps(build | {"files": [*sources, "Extra.cs"]})),
            sources,
            Event(),
        )
    for changed in (
        {"gap": "FileNotFoundException"},
        {"build": build | {"configuration": "Release"}},
    ):
        point.helper.write_text(f"print({json.dumps(changed)!r})")
        with pytest.raises(ValueError, match="Incomplete or changed"):
            query(snap, sources, Event())


def test_reject_stale_inputs_and_missing_tools(point: RoslynPoint, snap: Snapshot) -> None:
    with pytest.raises(ValueError, match="Stale"):
        point(snap, SOURCES | {"Decl.cs": b""}, Event())
    with pytest.raises(ValueError, match="compilation"):
        point(replace(snap, build="unknown"), SOURCES, Event())
    with pytest.raises(ValueError, match="Mismatched"):
        point(replace(snap, version="unknown"), SOURCES, Event())
    with pytest.raises(UnicodeDecodeError):
        replace(point, offset=3)(snap, SOURCES, Event())
    with pytest.raises(FileNotFoundError):
        replace(point, dotnet=snap.root / "missing")(snap, SOURCES, Event())
    point.helper.unlink()
    with pytest.raises(FileNotFoundError):
        point(snap, SOURCES, Event())


@pytest.mark.parametrize(
    "change",
    [
        {"role": "call"},
        {"site": {"file": FILE, "start": 8, "end": 9}},
        {"targets": [{"file": "outside.cs", "start": 0, "end": 1}]},
        {"targets": [{"file": FILE, "start": 0, "end": 3}]},
        {"targets": [{"file": FILE, "start": 0, "end": 500}]},
    ],
)
def test_bad_fact_rejects_response(
    point: RoslynPoint, snap: Snapshot, change: dict[str, object]
) -> None:
    fact = dict(role="declaration", display="M", site=dict(file=FILE, start=9, end=10), targets=[])
    payload = json.dumps(
        dict(provider="fixture", file=FILE, position=9, facts=[fact, fact | change])
    )
    point.helper.write_text(f"print({payload!r})")
    with pytest.raises(ValueError):
        point(snap, SOURCES, Event())


def test_bad_process(point: RoslynPoint, snap: Snapshot) -> None:
    point.helper.write_text("print('invalid')")
    with pytest.raises(json.JSONDecodeError):
        point(snap, SOURCES, Event())
    point.helper.write_text("raise SystemExit(2)")
    with pytest.raises(RuntimeError, match="status 2"):
        point(snap, SOURCES, Event())


@pytest.mark.skipif(os.name != "posix", reason="PID check uses signal zero")
def test_shutdown_reaps_helper(point: RoslynPoint, snap: Snapshot) -> None:
    point.helper.write_text("""
import os, time
from pathlib import Path
Path("pid").write_text(str(os.getpid()))
time.sleep(60)
""")
    host = SemanticWorkspace(
        snap.root,
        provider=snap.provider,
        version=snap.version,
        inputs=lambda: (BUILD, SOURCES),
        produce=point,
    )
    pid = snap.root / "pid"
    with host.watch(events=False):
        deadline = monotonic() + 5
        while not pid.exists():
            assert not host.error and monotonic() < deadline
            sleep(0.01)
    assert host.current() is None and monotonic() < deadline
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid.read_text()), 0)


def test_calls_preserve_physical_locations_and_exclude_dispatch(
    point: RoslynPoint, tmp_path: Path
) -> None:
    project = "App.csproj"
    caller = "void Main() { /*🌍*/ M(); M(); Log(); }"
    sources = {FILE: caller.encode("utf-8-sig"), "Decl.cs": b"void M() {}", project: b"<Project />"}
    build = dict(project=project, configuration="Debug", framework="net11.0", files=list(sources))
    snap = Snapshot.capture(
        tmp_path,
        sources,
        provider="Roslyn",
        version="fixture",
        build=json.dumps(build),
        generation="1",
    )
    query = RoslynCalls(point.dotnet, point.helper, project)
    owner = dict(file=FILE, start=5, end=9)
    target = dict(file="Decl.cs", start=5, end=6)

    def span(name: str) -> dict[str, object]:
        pos = len(caller[: caller.index(name)].encode("utf-16-le")) // 2
        return dict(file=FILE, start=pos, end=pos + 1)

    call = dict(role="call", display="Service.M()", site=span("M(); M"), owner=owner, target=target)
    declaration = call | dict(role="declaration", site=span("M(); Log"))
    missing = dict(role="unavailable", site=span("Log"))
    result = dict(provider="fixture", build=build, calls=[call, declaration, missing])

    with patch(
        "synapse.core.semantics.roslyn.run_helper", return_value=json.dumps(result).encode()
    ) as run:
        batch = query(snap, sources, Event())
        assert run.call_args.args[-1] == "--calls"
        request = json.loads(run.call_args.args[2])
        assert request == dict(root=str(tmp_path), build=build, hashes=dict(snap.hashes))
    offset = sources[FILE].index(b"M();")
    (fact,) = batch[FILE, offset]
    assert fact.site.original == (offset - 5, offset - 4)
    assert fact.owner and fact.owner.start == 8 and fact.targets[0].start == 5
    calls = CallBatch.collect(snap, batch)
    assert len(calls.outgoing) == len(calls.incoming) == 1
    assert dict(calls.excluded) == {"declaration": 1, "unavailable": 1}

    for invalid in (
        {"gap": "CS0121"},
        result | {"provider": "other"},
        result | {"build": build | {"configuration": "Release"}},
        result | {"calls": None},
        result | {"calls": [call, call]},
        *(
            result | {"calls": [call | replacement]}
            for replacement in (
                {"role": "candidate"},
                {"owner": target},
                {"owner": call["site"]},
                {"owner": None},
                {"sharedBody": target},
                {"sharedBody": call["site"]},
                {"sharedBody": {"file": FILE, "start": -1, "end": 42}},
                {"target": target | {"start": 4}},
                {"target": target | {"file": "outside.cs"}},
                {"site": span("🌍")},
                {"site": span("Log")},
            )
        ),
    ):
        with (
            patch(
                "synapse.core.semantics.roslyn.run_helper",
                return_value=json.dumps(invalid).encode(),
            ),
            pytest.raises(ValueError),
        ):
            query(snap, sources, Event())


def test_managed_calls_recheck_selected_build_and_inventory(
    point: RoslynPoint, tmp_path: Path
) -> None:
    project = "App.csproj"
    sources = SOURCES | {project: b"<Project />", "Options.props": b"local", "Ignored.cs": b"\xff"}
    selection = dict(project=project, configuration="Debug", framework="net11.0")
    snap = Snapshot.capture(
        tmp_path,
        sources,
        provider="Roslyn",
        version="fixture",
        build=json.dumps(selection | {"directory_digest": "a" * 64}),
        generation="1",
    )
    query = RoslynCalls(point.dotnet, point.helper, project, describe=True)
    selected = selection | dict(
        files=[project, *SOURCES, "Options.props"], projects=[{"name": project}]
    )
    legacy = dict(selected)
    selected["protocol"] = "synapse-roslyn/2"
    for responses in ([{"gap": "unsupported-inputs"}], [selected, {"gap": "unsupported-inputs"}]):
        with (
            patch(
                "synapse.core.semantics.roslyn.run_helper",
                side_effect=list(map(json.dumps, responses)),
            ),
            pytest.raises(UnsupportedInputs),
        ):
            query(snap, sources, Event())
    reply = dict(provider="fixture", build=selected, calls=[])
    with patch(
        "synapse.core.semantics.roslyn.run_helper",
        side_effect=[json.dumps(selected), json.dumps(reply)],
    ) as run:
        assert query.export(snap, sources, Event()) == ({}, None)
        first, second = run.call_args_list
        assert first.args[-1] == "--describe" and second.args[-1] == "--calls"
        assert json.loads(first.args[2]) == dict(root=str(tmp_path), managed=True, build=selection)
        assert json.loads(second.args[2]) == dict(
            root=str(tmp_path), managed=True, build=selected, hashes=dict(snap.hashes)
        )
    described = selected | {"documents": list(SOURCES)}
    for docs in ([], list(SOURCES)):
        build = described | {"documents": docs}
        with patch(
            "synapse.core.semantics.roslyn.run_helper",
            side_effect=[json.dumps(build), json.dumps(reply | {"build": build})],
        ):
            assert query.export(snap, sources, Event()) == ({}, frozenset(docs))
    for invalid in (None, FILE, [None], [project], ["Options.props"], ["Ignored.cs"]):
        build = described | {"documents": invalid}
        with (
            patch(
                "synapse.core.semantics.roslyn.run_helper",
                side_effect=[json.dumps(build), json.dumps(reply | {"build": build})],
            ),
            pytest.raises(ValueError, match="Invalid Roslyn documents"),
        ):
            query.export(snap, sources, Event())
    omitted = described | {"documents": ["Decl.cs"]}
    for desc, result in (
        (legacy, reply | {"build": legacy}),
        (described, reply),
        (described, reply | {"build": omitted}),
        (described, {"gap": "CS0103"}),
        (
            omitted,
            reply
            | {
                "build": omitted,
                "calls": [dict(site=dict(file=FILE, start=9, end=10), role="unavailable")],
            },
        ),
        ({"gap": "CS0121"}, reply),
        (selected | {"framework": "other"}, reply),
        (selected | {"files": [project, "missing.props"]}, reply),
        (selected, reply | {"build": selected | {"projects": []}}),
        (
            selected,
            reply
            | {"calls": [dict(site=dict(file="Ignored.cs", start=0, end=1), role="unavailable")]},
        ),
    ):
        with (
            patch(
                "synapse.core.semantics.roslyn.run_helper",
                side_effect=[json.dumps(desc), json.dumps(result)],
            ),
            pytest.raises(ValueError),
        ):
            query(snap, sources, Event())
