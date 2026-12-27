"""Protocol checks without a Node installation."""

import json
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest

from synapse.core.semantics import CallBatch, Snapshot, TypeScriptCalls

SOURCES = {
    "tsconfig.json": b"{}",
    "main.ts": "function go(){/*🧭*/run()}".encode("utf-8-sig"),
    "lib.ts": b"export function work(){}",
}
SITE = {"file": "main.ts", "start": 20, "end": 23, "text": "run"}
OWNER = {"file": "main.ts", "start": 9, "end": 11, "text": "go"}
TARGET = {"file": "lib.ts", "start": 16, "end": 20, "text": "work"}
CALL = dict(site=SITE, owner=OWNER, target=TARGET)


@pytest.fixture
def project(tmp_path: Path) -> tuple[TypeScriptCalls, Snapshot]:
    root = tmp_path / "project"
    root.mkdir()
    tool = tmp_path / "external"
    tool.touch()
    return TypeScriptCalls(tool, tool, tool), Snapshot.capture(
        root, SOURCES, provider="TypeScript", version="6.0.3", build="tsconfig.json", generation="1"
    )


def test_program_files(project: tuple[TypeScriptCalls, Snapshot]) -> None:
    query, snapshot = project
    with patch("synapse.core.semantics.typescript.run_helper") as run:
        run.return_value = b'{"version":"6.0.3","calls":[]}'
        assert query.export(snapshot, SOURCES, Event()) == ({}, None)
        for files in ([], ["lib.ts"]):
            run.return_value = json.dumps(
                dict(version=snapshot.version, calls=[], programFiles=files)
            ).encode()
            assert query.export(snapshot, SOURCES, Event()) == ({}, frozenset(files))


@pytest.mark.parametrize("files", [None, "main.ts", [[]], ["unknown.ts"], ["main.ts"], ["lib.ts"]])
def test_invalid_program_files(project: tuple[TypeScriptCalls, Snapshot], files: object) -> None:
    query, snapshot = project
    raw = json.dumps(dict(version=snapshot.version, calls=[CALL], programFiles=files)).encode()
    with (
        patch("synapse.core.semantics.typescript.run_helper", return_value=raw),
        pytest.raises(ValueError),
    ):
        query.export(snapshot, SOURCES, Event())


def test_physical_alias_and_unavailable(project: tuple[TypeScriptCalls, Snapshot]) -> None:
    query, snapshot = project
    pos = SOURCES["main.ts"].index(b"run")
    with patch("synapse.core.semantics.typescript.run_helper") as run:
        run.return_value = json.dumps(dict(version=snapshot.version, calls=[CALL])).encode()
        (fact,) = query(snapshot, SOURCES, Event())["main.ts", pos]
        assert fact.site.original == (20, 23)
        assert fact.symbol == "work" and fact.targets[0].file == "lib.ts"
        assert fact.owner and fact.owner.start == 12
        run.return_value = json.dumps(
            dict(version=snapshot.version, calls=[dict(site=SITE)])
        ).encode()
        assert query(snapshot, SOURCES, Event()) == {("main.ts", pos): ()}


def test_method_declaration_never_becomes_a_path(project: tuple[TypeScriptCalls, Snapshot]) -> None:
    query, snapshot = project
    row = dict(site=SITE, declaration=dict(owner=OWNER, target=TARGET))
    raw = json.dumps(dict(version=snapshot.version, calls=[row])).encode()
    texts = {name: data.decode() for name, data in SOURCES.items()}
    batch = query.decode(snapshot, SOURCES, texts, raw)
    (fact,) = batch["main.ts", SOURCES["main.ts"].index(b"run")]
    assert fact.role == "declaration" and fact.targets[0].file == "lib.ts"
    paths = CallBatch.collect(snapshot, batch)
    assert not paths.outgoing and not paths.incoming
    assert paths.excluded == (("declaration", 1),)


@pytest.mark.parametrize(
    "calls",
    [
        [CALL, CALL],
        [CALL | {"declaration": dict(owner=OWNER, target=TARGET)}],
        [dict(site=SITE, declaration=None)],
        [dict(site=SITE, declaration=dict(owner=OWNER))],
        [CALL | {"site": SITE | {"text": "bad"}}],
        [CALL | {"target": TARGET | {"file": "other.ts"}}],
        [CALL | {"target": TARGET | {"start": 15}}],
        [CALL | {"owner": TARGET}],
        [CALL | {"owner": SITE}],
        [dict(site=SITE, owner=OWNER)],
        None,
    ],
)
def test_bad_calls(project: tuple[TypeScriptCalls, Snapshot], calls: object) -> None:
    query, snapshot = project
    with (
        patch(
            "synapse.core.semantics.typescript.run_helper",
            return_value=json.dumps(dict(version=snapshot.version, calls=calls)).encode(),
        ),
        pytest.raises(ValueError),
    ):
        query(snapshot, SOURCES, Event())


@pytest.mark.parametrize(
    "package",
    [
        "node_modules/pkg/lib.ts",
        "node_modules/pkg/lib.tsx",
        "node_modules/pkg/lib.js",
        "lib.d.ts",
        "lib.jsx",
    ],
)
def test_invalid_path_target(project: tuple[TypeScriptCalls, Snapshot], package: str) -> None:
    query, snapshot = project
    sources = SOURCES | {package: SOURCES["lib.ts"]}
    snap = Snapshot.capture(
        snapshot.root,
        sources,
        provider=snapshot.provider,
        version=snapshot.version,
        build=snapshot.build,
        generation=snapshot.generation,
    )
    call = CALL | {"target": TARGET | {"file": package}}
    with (
        patch(
            "synapse.core.semantics.typescript.run_helper",
            return_value=json.dumps(
                dict(version=snap.version, calls=[call], programFiles=["main.ts", package])
            ).encode(),
        ),
        pytest.raises(ValueError, match="Invalid TypeScript name"),
    ):
        query(snap, sources, Event())


def test_reject_stale_snapshot_and_workspace_tool(
    project: tuple[TypeScriptCalls, Snapshot],
) -> None:
    query, snapshot = project
    local = snapshot.root / "typescript.js"
    local.touch()
    with patch("synapse.core.semantics.typescript.run_helper") as run:
        with pytest.raises(ValueError, match="external"):
            replace(query, compiler=local)(snapshot, SOURCES, Event())
        with pytest.raises(ValueError, match="snapshot"):
            query(snapshot, SOURCES | {"base.json": b"{}"}, Event())
        cancel = Event()
        cancel.set()
        assert query(snapshot, SOURCES, cancel) == {}
        run.assert_not_called()
        run.return_value = b'{"version":"other","calls":[]}'
        with pytest.raises(ValueError, match="response"):
            query(snapshot, SOURCES, Event())
