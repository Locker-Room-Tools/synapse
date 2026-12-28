"""Local Go protocol and handle binding without a Go toolchain."""

import json
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_backend_target
from synapse.core.semantics import CallBatch, GoProducer, Snapshot
from synapse.core.workspace import db_path

FILE = "main.go"
RAW = "package main\nfunc main(){ /* 🌍 */ run() }\nfunc run(){}\n".encode()
SOURCES = {"go.mod": b"module demo\n", FILE: RAW, "off.go": b"//go:build off\n\npackage main\n"}
BUILD = dict(
    Compiler="test",
    GOOS="linux",
    GOARCH="amd64",
    Tags=[],
    Packages={"demo": {"Files": [FILE], "Imports": []}},
)
SITE = RAW.index(b"run")


def span(pos: int, n: int = 3) -> dict[str, object]:
    return dict(File=FILE, Start=pos, End=pos + n)


CALL = dict(
    Site=span(SITE),
    Target=span(RAW.rindex(b"run")),
    Owner=span(RAW.index(b"main("), 4),
    Role="call",
    Symbol="demo.run",
)


@pytest.fixture
def snap(tmp_path: Path) -> Snapshot:
    return Snapshot.capture(
        tmp_path,
        SOURCES,
        provider="go/packages",
        version="test",
        build=json.dumps(BUILD),
        generation="1",
    )


def test_same_name_package_and_function(snap: Snapshot) -> None:
    for name, data in SOURCES.items():
        (snap.root / name).write_bytes(data)
    assert not index_workspace(snap.root).failed_files
    index = SymbolIndex(db_path(snap.root), read_only=True)
    with index.read_session() as reads:
        owners = [s for s in reads.list_symbols_for_file(FILE) if s.name == "main"]
        assert len(owners) == 2
        owner = next(s for s in owners if s.start_byte == RAW.index(b"func main"))
    producer = GoProducer(snap.root / "helper")
    with patch(
        "synapse.core.semantics.go.run_helper",
        return_value=json.dumps(dict(Build=BUILD, Facts=[CALL])).encode(),
    ):
        batch = producer(snap, SOURCES, Event())
    binding, reply = inspect_backend_target(
        index, batch[FILE, SITE], workspace_root=snap.root, current=lambda: snap
    )
    assert reply and binding.call_site and binding.owner_handle == symbol_handle(owner.id)
    assert binding.call_site.from_symbol_id == owner.id
    assert binding.call_site.source == "go/packages"


def test_interface_declaration_is_not_a_path(snap: Snapshot) -> None:
    row = CALL | dict(Owner=None, Role="declaration")
    with patch(
        "synapse.core.semantics.go.run_helper",
        return_value=json.dumps(dict(Build=BUILD, Facts=[row])).encode(),
    ):
        batch = GoProducer(snap.root / "helper")(snap, SOURCES, Event())
    calls = CallBatch.collect(snap, batch)
    assert not calls.incoming and not calls.outgoing
    assert dict(calls.excluded) == {"declaration": 1}


def test_external_calls_leave_local_edges_intact(snap: Snapshot) -> None:
    other = RAW.index(b"main(")
    reply = dict(Build=BUILD, Facts=[CALL], External=[span(other, 4)])
    with patch("synapse.core.semantics.go.run_helper", return_value=json.dumps(reply).encode()):
        batch = GoProducer(snap.root / "helper")(snap, SOURCES, Event())
    assert batch[FILE, other] == ()
    calls = CallBatch.collect(snap, batch)
    assert len(calls.outgoing) == len(calls.incoming) == 1
    assert dict(calls.excluded) == {"unavailable": 1}


@pytest.mark.parametrize(
    "reply",
    [
        dict(Gap="incomplete"),
        dict(Build=BUILD | {"Tags": ["off"]}, Facts=[CALL]),
        dict(Build=BUILD | {"Modules": {"demo": {"Replacement": "./other"}}}, Facts=[CALL]),
        dict(Build=BUILD, Facts=[CALL], External=[CALL["Site"]]),
        dict(Build=BUILD, Facts=[], External=[span(SITE), span(SITE)]),
        dict(Build=BUILD, Facts=[], External=[span(SITE) | {"File": "off.go"}]),
        dict(Build=BUILD, Facts=[], External=None),
        dict(Build=BUILD, Facts=[CALL, CALL]),
        dict(Build=BUILD, Facts=[CALL | {"Owner": None}]),
        dict(Build=BUILD, Facts=[CALL | {"Role": "candidate"}]),
        dict(Build=BUILD, Facts=[CALL | {"Target": span(0)}]),
        dict(Build=BUILD, Facts=[CALL | {"Target": span(0) | {"File": "off.go"}}]),
        dict(Build=BUILD, Facts=[CALL | {"Target": span(len(RAW))}]),
    ],
)
def test_bad_export(snap: Snapshot, reply: dict[str, object]) -> None:
    with (
        patch("synapse.core.semantics.go.run_helper", return_value=json.dumps(reply).encode()),
        pytest.raises(ValueError),
    ):
        GoProducer(snap.root / "helper")(snap, SOURCES, Event())


def test_input_guard_and_missing_helper(snap: Snapshot) -> None:
    producer = GoProducer(snap.root / "missing")
    with pytest.raises(FileNotFoundError):
        producer(snap, SOURCES, Event())
    with pytest.raises(ValueError, match="build"):
        producer(replace(snap, version="other"), SOURCES, Event())
    with pytest.raises(ValueError, match="Stale"):
        producer(snap, SOURCES | {FILE: RAW + b" "}, Event())
    cancel = Event()
    cancel.set()
    assert producer(snap, SOURCES, cancel) == {}


@pytest.mark.parametrize("bound", [False, True])
def test_discovery_validates_target_and_package_identity(snap: Snapshot, bound: bool) -> None:
    selected = {k: v for k, v in BUILD.items() if k != "Packages"}
    snap = replace(snap, build=json.dumps(selected))
    sdk = snap.root.parent / "sdk" if bound else None
    produce = GoProducer(snap.root / "helper", describe=True, sdk=sdk)
    for description, actual in (
        (BUILD | {"GOARCH": "other"}, BUILD),
        (BUILD, BUILD | {"Modules": {"other": {}}}),
        ({"Gap": "no module"}, BUILD),
    ):
        with (
            patch(
                "synapse.core.semantics.go.run_helper",
                side_effect=[json.dumps(description), json.dumps(dict(Build=actual, Facts=[CALL]))],
            ),
            pytest.raises(ValueError),
        ):
            produce(snap, SOURCES, Event())
    with patch(
        "synapse.core.semantics.go.run_helper",
        side_effect=[json.dumps(BUILD), json.dumps(dict(Build=BUILD, Facts=[CALL]))],
    ) as run:
        batch = produce(snap, SOURCES, Event())
        assert run.call_args_list[0].args[-1] == "--describe"
        assert run.call_count == 2
        for call in run.call_args_list:
            env = call.kwargs.get("env")
            if bound:
                assert env is not None and env["GOROOT"] == str(sdk)
            else:
                assert env is None
        assert batch[FILE, SITE][0].snapshot == snap


def test_export_retains_selected_files_without_calls(snap: Snapshot) -> None:
    sources = SOURCES | {"quiet.go": b"package main\nfunc quiet(){}\n"}
    build = BUILD | {"Packages": {"demo": {"Files": [FILE, "quiet.go"], "Imports": []}}}
    snapshot = Snapshot.capture(
        snap.root,
        sources,
        provider=snap.provider,
        version=snap.version,
        build=json.dumps(build),
        generation="2",
    )
    with patch(
        "synapse.core.semantics.go.run_helper",
        return_value=json.dumps(dict(Build=build, Facts=[CALL])).encode(),
    ):
        facts, selected = GoProducer(snap.root / "helper").export(snapshot, sources, Event())
    assert set(facts) == {(FILE, SITE)}
    assert selected == frozenset({FILE, "quiet.go"})


def test_child_module_translates_helper_coordinates_and_hashes(snap: Snapshot) -> None:
    sources = {"alpha/" + name: raw for name, raw in SOURCES.items()}
    snapshot = Snapshot.capture(
        snap.root,
        sources,
        provider=snap.provider,
        version=snap.version,
        build=snap.build,
        generation="2",
    )
    producer = GoProducer(snap.root / "helper", prefix="alpha/")
    with patch(
        "synapse.core.semantics.go.run_helper",
        return_value=json.dumps(dict(Build=BUILD, Facts=[CALL])).encode(),
    ) as run:
        facts, selected = producer.export(snapshot, sources, Event())
    request = json.loads(run.call_args.args[2])
    assert request["Hashes"] == dict(snap.hashes) and not request["Workspace"]
    assert request["Root"] != str(snap.root) and not Path(request["Root"]).exists()
    assert selected == {"alpha/main.go"}
    (fact,) = facts["alpha/main.go", SITE]
    assert fact.snapshot == snapshot and fact.owner is not None
    assert {loc.file for loc in (fact.site, fact.owner, *fact.targets)} == selected
    with (
        patch("synapse.core.semantics.go.run_helper", side_effect=AssertionError),
        pytest.raises(ValueError, match="outside approved module"),
    ):
        producer.export(
            replace(
                snapshot,
                hashes=(*snapshot.hashes, ("beta/go.mod", dict(snap.hashes)["go.mod"])),
            ),
            sources | {"beta/go.mod": SOURCES["go.mod"]},
            Event(),
        )
