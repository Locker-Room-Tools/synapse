"""Ordinary inspection may reuse a ready Roslyn result without displacing source."""

import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, estimate_tokens, inspect_symbols
from synapse.core.navigation.budget import serialize
from synapse.core.semantics import CallBatch, Evidence, Location, Snapshot
from synapse.core.watch import PathOwners, SemanticWorkspace
from synapse.core.workspace import db_path


def published_overload(root: Path) -> tuple[SymbolIndex, InspectRequest, SemanticWorkspace, str]:
    file = "Fees.cs"
    source = (
        "static class Fees\n{\n"
        "    static int Pick(string n) => 0;\n"
        "    static int Pick(int n) => n;\n"
        "    public static int Run(int amount)\n    {\n"
        + "".join(f"        amount += {i};\n" for i in range(1, 53))
        + "        return /* café */ Pick(amount);\n    }\n}\n"
    ).encode()
    (root / file).write_bytes(source)
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        methods = {s.start_line: symbol_handle(s.id) for s in reads.list_symbols_for_file(file)}
    req = InspectRequest((methods[5],))
    host = SemanticWorkspace(
        root,
        provider="Roslyn",
        version="1",
        path_languages=("csharp",),
        inputs=lambda: ("test", {file: (root / file).read_bytes()}),
        produce=lambda *_: pytest.fail("ordinary inspection started analysis"),
    )
    snap = Snapshot.capture(
        root, {file: source}, provider="Roslyn", version="1", build="test", generation="one"
    )
    start = source.index(b"Pick(amount)")
    dest = source.index(b"Pick(int")
    owner = source.index(b"Run")
    fact = Evidence(
        snap,
        Location(file, start, start + 4, ()),
        "call",
        "Fees.Pick(int)",
        (Location(file, dest, dest + 4, ()),),
        Location(file, owner, owner + 3, ()),
    )
    host._requested = snap
    host._published = {(file, start): (fact,)}
    host._calls = CallBatch.collect(snap, host._published)
    return index, req, host, methods[4]


def test_published_overload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    index, req, host, target = published_overload(root)
    raw = inspect_symbols(index, req, workspace_root=root)
    owners = PathOwners(root, {"csharp": host})

    def read(request: InspectRequest = req) -> str:
        return inspect_symbols(index, request, workspace_root=root, workspace=owners)

    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    result = read()
    page = json.loads(result)
    (call,) = page.pop("published_calls")
    assert call == dict(
        use=[59, 28],
        provider="Roslyn",
        role="call",
        h=target,
        file="Fees.cs",
        line=4,
        source="    static int Pick(int n) => n;",
        truncated=False,
    )
    assert page["symbols"][0]["src"]["lines"] == [5, 60]
    assert page["budget"]["estimated_tokens"] == estimate_tokens(result)
    page["budget"]["estimated_tokens"] = json.loads(raw)["budget"]["estimated_tokens"]
    assert serialize(page) == raw

    boundary = estimate_tokens(result.replace('"budget_tokens":2400', '"budget_tokens":999'))
    tight = replace(req, token_budget=boundary - 1)
    baseline = inspect_symbols(index, tight, workspace_root=root)
    assert json.loads(baseline)["symbols"] == page["symbols"]
    assert read(tight) == baseline
    assert "published_calls" in json.loads(read(replace(req, token_budget=tight.token_budget + 1)))
    with host._lock:
        assert read() == raw
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
    assert read() == raw
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    confirm = host.confirm_calls

    def withdraw(batch: CallBatch) -> bool:
        host.invalidate()
        return confirm(batch)

    with patch.object(host, "confirm_calls", side_effect=withdraw):
        assert read() == raw
    assert host.calls() is None
    assert read() == raw


def test_saved_change_drops_overload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    index, req, host, _ = published_overload(root)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    file = root / "Fees.cs"
    file.write_bytes(b"// moved\n" + file.read_bytes())
    raw = inspect_symbols(index, req, workspace_root=root)
    assert inspect_symbols(index, req, workspace_root=root, workspace=host) == raw
