"""One structural snapshot, one published generation and an optional pair of calls."""

import json
import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from synapse.core.index import ReadProjections, SymbolIndex, symbol_handle
from synapse.core.navigation import InspectRequest, estimate_tokens, inspect_symbols
from synapse.core.semantics import CallBatch, Location, Snapshot
from synapse.core.watch import javac_workspace
from tests.core.navigation.test_java_call_target import (
    APP,
    COLUMN,
    FEES,
    project,
    published,
    ready,
    relations,
)
from tests.core.navigation.test_java_call_target import (
    jdk as jdk,
)


def pair(
    root: Path, fees: bytes = FEES, *, app: bytes = APP
) -> tuple[SymbolIndex, InspectRequest, Mock, CallBatch]:
    index, caller = project(root, fees, app=app)
    host, snap, first = published(root, fees, app=app)
    host.path_languages = ("java",)
    start = app.rindex(b"pick")
    dest = fees.index(b"pick(Byte")
    second = replace(
        first,
        site=Location("App.java", start, start + 4, ()),
        targets=(Location("Fees.java", dest, dest + 4, ()),),
    )
    batch = CallBatch.collect(snap, {("App.java", f.site.start): (f,) for f in (first, second)})
    host.calls.return_value = batch
    return index, InspectRequest((caller,)), host, batch


def test_inline_java_budget_and_gates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    fees = FEES.replace(b"// one", b"// " + b"a" * 650)
    index, request, host, batch = pair(root, fees)
    baseline = inspect_symbols(index, request, workspace_root=root)

    def read() -> str:
        return inspect_symbols(index, request, workspace_root=root, inline_java=host)

    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root.parent))
    assert read() == baseline
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    assert inspect_symbols(index, request, workspace_root=root, workspace=host) == baseline
    assert (
        inspect_symbols(index, request, workspace_root=root, workspace=Mock(), inline_java=host)
        == baseline
    )
    host.calls.assert_not_called()
    for excluded in (
        replace(request, focus="source"),
        replace(request, line=2),
        replace(request, symbols=request.symbols * 2),
    ):
        assert inspect_symbols(
            index, excluded, workspace_root=root, inline_java=host
        ) == inspect_symbols(index, excluded, workspace_root=root)
    host.calls.assert_not_called()
    full = read()
    assert "javac_calls" in json.loads(full)
    limit = estimate_tokens(full)
    assert limit > 500
    request = replace(request, token_budget=limit)
    exact = read()
    assert "javac_calls" in json.loads(exact)
    assert estimate_tokens(exact) == json.loads(exact)["budget"]["estimated_tokens"] == limit
    request = replace(request, token_budget=limit - 1)
    assert read() == inspect_symbols(index, request, workspace_root=root)
    request = replace(request, token_budget=2400)
    other = replace(batch.snapshot, generation="next")
    key, fact = batch.outgoing[1]
    for invalid in (
        None,
        replace(batch, snapshot=replace(batch.snapshot, provider="kotlinc")),
        replace(batch, outgoing=batch.outgoing[:1]),
        replace(batch, outgoing=batch.outgoing * 17),
        replace(batch, outgoing=(batch.outgoing[0], (key, replace(fact, snapshot=other)))),
        replace(batch, outgoing=(batch.outgoing[0], (key, replace(fact, owner=None)))),
    ):
        host.calls.return_value = invalid
        assert read() == baseline
    host.calls.return_value = batch

    def revoke_grant() -> Snapshot:
        del os.environ["SYNAPSE_TRUSTED_WORKSPACE"]
        return batch.snapshot

    with patch.dict(os.environ), patch.object(host, "current", side_effect=revoke_grant):
        assert read() == baseline
    host.current.return_value = other
    assert read() == baseline
    host.current.return_value = batch.snapshot
    for name, data in (("Fees.java", fees), ("App.java", APP)):
        (root / name).write_bytes(data + b" ")
        assert read() == inspect_symbols(index, request, workspace_root=root)
        (root / name).write_bytes(data)
    assert read() == full


@pytest.mark.parametrize("extra", [b"other()", b"System.nanoTime()"])
def test_mixed_line_with_third_reference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: bytes
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    app = APP.replace(b"pick(box);", b"pick(box) + (int) " + extra + b";")
    index, request, host, _ = pair(root, app=app)
    raw = inspect_symbols(index, request, workspace_root=root)
    assert json.loads(raw)["symbols"][0]["out_total"] == 3
    assert inspect_symbols(index, request, workspace_root=root, inline_java=host) == raw


@pytest.mark.parametrize("mixed", [False, True])
def test_live_inline_java(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, jdk: Path, mixed: bool
) -> None:
    work = tmp_path.resolve()
    root = work / "project"
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    app = APP
    fees = FEES
    if mixed:
        app = APP.replace(b"+ Fees.pick(box)", b"+ other() + Fees.pick(box)").replace(
            b"int other()", b"static int other()"
        )
        app = app.replace(
            b"return 0; }",
            b"""return 0; }
    int crowded(byte b) { return Fees.pick(b) + Fees.pick(b) + Fees.pick(b); }""",
        )
        fees = FEES.replace(b"// one", b"// " + b"a" * 650)
    index, caller = project(root, fees, app=app)
    request = InspectRequest((caller,))
    before = relations(index)
    baseline = inspect_symbols(index, request, workspace_root=root)
    host = javac_workspace(
        root,
        java=jdk / "java",
        helper=work / "SynapseJavac.class",
        sources=("App.java", "Fees.java"),
    )

    def read() -> str:
        return inspect_symbols(index, request, workspace_root=root, inline_java=host)

    assert read() == baseline
    with host.watch(events=False):
        snap = ready(host)
        session = index.read_session
        with (
            patch.object(index, "read_session", wraps=session) as opened,
            patch("synapse.core.semantics.java.run_helper") as run,
        ):
            full = read()
            opened.assert_called_once()
            run.assert_not_called()
        page = json.loads(full)
        calls = page.pop("javac_calls")
        assert [(c["use"], c["file"], c["line"]) for c in calls] == [
            ([2, COLUMN], "Fees.java", 3),
            ([2, app.splitlines()[1].rindex(b"pick") + 1], "Fees.java", 2),
        ]
        assert "return 1;" in calls[0]["source"] and "return 2;" in calls[1]["source"]
        original = json.loads(baseline)
        assert page["budget"]["estimated_tokens"] == estimate_tokens(full) <= 2400
        page["budget"]["estimated_tokens"] = original["budget"]["estimated_tokens"]
        assert page == original
        if mixed:
            entry = original["symbols"][0]
            assert entry["out_total"] == 3
            (extra,) = [g for g in entry["refs_out"] if g[1] == "other"]
            assert extra[0] and extra[4][0][2] == "unique-name"
            batch = host.calls()
            assert batch
            with session() as reads:
                (crowded,) = [
                    s for s in reads.list_symbols_for_file("App.java") if s.name == "crowded"
                ]
            assert len(batch.candidates(crowded, False, 32) or ()) == 3
            third = InspectRequest((symbol_handle(crowded.id),))
            raw = inspect_symbols(index, third, workspace_root=root)
            sites = json.loads(raw)["symbols"][0]["refs_out"][0][4]
            assert [site[2] for site in sites] == ["ambiguous"] * 3
            assert inspect_symbols(index, third, workspace_root=root, inline_java=host) == raw
            assert estimate_tokens(full) > 500
            tight = replace(request, token_budget=500)
            assert inspect_symbols(
                index, tight, workspace_root=root, inline_java=host
            ) == inspect_symbols(index, tight, workspace_root=root)
            wrong = app.index(b"other()", app.index(b"static"))
            selected = [f for _, f in batch.outgoing if f.site.start < wrong]
            assert len(selected) == 3
            for fact in selected:
                invalid = [replace(fact, owner=Location("App.java", wrong, wrong + 5, ()))]
                if fact.symbol == "other":
                    first = next(f for f in selected if f.symbol == "pick")
                    invalid.append(replace(fact, targets=first.targets))
                for forged in invalid:
                    rows = tuple((k, forged if f == fact else f) for k, f in batch.outgoing)
                    with patch.object(host, "calls", return_value=replace(batch, outgoing=rows)):
                        assert read() == baseline

        @contextmanager
        def withdraw() -> Iterator[ReadProjections]:
            with session() as reads:
                yield reads
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(host.invalidate).result(timeout=3)

        with patch.object(index, "read_session", withdraw):
            assert read() == baseline
        assert ready(host) != snap
        assert read() == full
        (root / "Fees.java").write_bytes(fees.replace(b"return 1", b"return 9"))
        assert read() == baseline
        (root / "Fees.java").write_bytes(fees)
        assert ready(host).hashes == snap.hashes
        assert read() == full
    assert read() == baseline
    assert relations(index) == before


def test_inline_java_wire_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def inspect(padding: int) -> tuple[str, str]:
        root = tmp_path.resolve() / str(padding)
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        app = APP.replace(b"pick(box);", b"pick(box); /*" + b"x" * padding + b"*/")
        index, request, host, _ = pair(root, app=app)
        return (
            inspect_symbols(index, request, workspace_root=root),
            inspect_symbols(index, request, workspace_root=root, inline_java=host),
        )

    # The single-line method repeats the padding in the signature and source.
    _, probe = inspect(4000)
    assert "javac_calls" in json.loads(probe)
    padding = 4000 + (9600 - len(probe)) // 2
    raw, exact = inspect(padding)
    assert raw != exact and 9599 <= len(exact) <= 9600
    raw, over = inspect(padding + 1)
    assert raw == over and "src" in json.loads(raw)["symbols"][0]
    raw, omitted = inspect(8000)
    assert raw == omitted and "src" not in json.loads(raw)["symbols"][0]
