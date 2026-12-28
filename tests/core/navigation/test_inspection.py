"""Batch inspection behavior over hand-built indexes."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from synapse.core.index import ReadProjections, SymbolIndex, symbol_handle
from synapse.core.models import Confidence, ResolutionMethod, Symbol, SymbolKind
from synapse.core.navigation import InspectFocus, InspectRequest, inspect_symbols
from synapse.core.navigation.budget import CHARS_PER_TOKEN
from tests.core.navigation.builders import (
    add_file,
    build_index,
    decode_inspection,
    decode_site,
    make_contains,
    make_reference,
    make_symbol,
    sync_disk_hashes,
)


def _workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "ws"
    workspace.mkdir(exist_ok=True)
    return workspace


def _write_source(workspace: Path, file_path: str, line_count: int) -> None:
    absolute = workspace / file_path
    absolute.parent.mkdir(parents=True, exist_ok=True)
    absolute.write_text("\n".join(f"line {i}" for i in range(1, line_count + 1)), encoding="utf-8")


def _service_index(tmp_path: Path) -> tuple[SymbolIndex, Path]:
    """One service method with an exact caller, a scoped callee, and a non-call ref."""
    workspace = _workspace(tmp_path)
    index = build_index(tmp_path)
    service = make_symbol(
        "py:service",
        "Service",
        "app/service.py",
        kind=SymbolKind.CLASS,
        line=1,
        end_line=30,
    )
    method = make_symbol(
        "py:method",
        "authenticate",
        "app/service.py",
        line=5,
        end_line=12,
        container_id="py:service",
        qualified_name="Service.authenticate",
        signature="def authenticate(self, user):",
    )
    helper = make_symbol("py:helper", "hash_password", "app/crypto.py", line=2)
    caller = make_symbol("py:caller", "handle_login", "app/handlers.py", line=3)
    mentioner = make_symbol("py:mention", "DocsIndex", "app/docs.py", kind=SymbolKind.CLASS, line=8)
    add_file(
        index,
        "app/service.py",
        [service, method],
        [
            make_contains("py:service", "py:method", "app/service.py"),
            make_reference(
                "r-callee",
                from_symbol_id="py:method",
                to_symbol_id="py:helper",
                from_file_path="app/service.py",
                to_file_path="app/crypto.py",
                resolution=ResolutionMethod.SCOPED,
                line=8,
            ),
        ],
    )
    add_file(index, "app/crypto.py", [helper])
    add_file(
        index,
        "app/handlers.py",
        [caller],
        [
            make_reference(
                "r-caller",
                from_symbol_id="py:caller",
                to_symbol_id="py:method",
                from_file_path="app/handlers.py",
                resolution=ResolutionMethod.EXACT,
                line=4,
            )
        ],
    )
    add_file(
        index,
        "app/docs.py",
        [mentioner],
        [
            make_reference(
                "r-mention",
                from_symbol_id="py:mention",
                to_symbol_id="py:method",
                from_file_path="app/docs.py",
                resolution=ResolutionMethod.SCOPED,
                line=9,
                usage_kind="mention",
                confidence=Confidence.MEDIUM,
            )
        ],
    )
    _write_source(workspace, "app/service.py", 30)
    return index, workspace


def _inspect(
    index: SymbolIndex,
    workspace: Path,
    symbols: tuple[str, ...],
    token_budget: int = 2400,
) -> dict[str, Any]:
    sync_disk_hashes(index, workspace)
    result = inspect_symbols(
        index,
        InspectRequest(symbols=symbols, token_budget=token_budget),
        workspace_root=workspace,
    )
    return decode_inspection(result)


def test_inspection_returns_definition_relations_and_source_verbatim(tmp_path: Path) -> None:
    index, workspace = _service_index(tmp_path)
    payload = _inspect(index, workspace, (symbol_handle("py:method"),))

    symbols = payload["symbols"]
    assert isinstance(symbols, list)
    entry = symbols[0]
    site_fields = payload["site_fields"]
    assert entry["h"] == symbol_handle("py:method")
    assert entry["n"] == "Service.authenticate"
    assert entry["sig"] == "def authenticate(self, user):"
    assert entry["parent"]["n"] == "Service"
    assert entry["lines"] == [5, 12]

    assert entry["siblings"] == [{"h": symbol_handle("py:service"), "n": "Service", "l": 1}]

    callers = entry["callers"]
    assert len(callers) == 1
    assert callers[0]["n"] == "handle_login"
    assert callers[0]["l"] == 3
    site = decode_site(site_fields, callers[0]["sites"][0])
    assert site["res"] == "exact"
    assert site["conf"] == "high"
    assert site["use"] == "invocation"
    assert site["l"] == 4

    callees = entry["callees"]
    assert len(callees) == 1
    assert callees[0]["n"] == "hash_password"
    assert callees[0]["l"] == 2
    assert decode_site(site_fields, callees[0]["sites"][0])["res"] == "scoped"

    # A `mention` is not a call kind Python advertises, so it stays neutral evidence
    # even though its far endpoint is a callable declaration.
    refs_in = entry["refs_in"]
    assert len(refs_in) == 1
    mention = decode_site(site_fields, refs_in[0]["sites"][0])
    assert mention["use"] == "mention"
    assert mention["conf"] == "medium"

    assert entry["in_total"] == 2
    assert entry["out_total"] == 1
    src = entry["src"]
    assert src["lines"] == [5, 12]
    assert src["text"].startswith("line 5")
    assert src["truncated"] is False

    coverage = payload["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["scope"] == "selected-symbol-one-hop"
    assert coverage["selected"] == 1
    assert coverage["requested"] == 1
    assert payload["payload_complete"] is True


def test_stable_ids_and_handles_are_both_accepted(tmp_path: Path) -> None:
    index, workspace = _service_index(tmp_path)
    payload = _inspect(index, workspace, ("py:method", symbol_handle("py:helper")))

    symbols = payload["symbols"]
    assert isinstance(symbols, list)
    assert [entry["h"] for entry in symbols] == [
        symbol_handle("py:method"),
        symbol_handle("py:helper"),
    ]


def test_missing_handles_are_reported_not_invented(tmp_path: Path) -> None:
    index, workspace = _service_index(tmp_path)
    ghost = "s_" + "A" * 22
    payload = _inspect(index, workspace, (symbol_handle("py:method"), ghost, "py:ghost-id"))

    assert payload["missing"] == [ghost, "py:ghost-id"]
    coverage = payload["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["selected"] == 1
    assert coverage["requested"] == 3


def test_unresolved_incoming_references_surface_as_hypotheses(tmp_path: Path) -> None:
    index, workspace = _service_index(tmp_path)
    add_file(
        index,
        "app/loose.py",
        [make_symbol("py:loose", "loose_caller", "app/loose.py", line=1)],
        [
            make_reference(
                "r-unresolved",
                from_symbol_id="py:loose",
                to_symbol_id=None,
                from_file_path="app/loose.py",
                to_name="authenticate",
                resolution=ResolutionMethod.UNRESOLVED,
                line=7,
            )
        ],
    )
    payload = _inspect(index, workspace, (symbol_handle("py:method"),))

    symbols = payload["symbols"]
    assert isinstance(symbols, list)
    hypotheses = symbols[0]["hypotheses"]
    assert len(hypotheses) == 1
    hypothesis = decode_site(payload["site_fields"], hypotheses[0])
    assert hypothesis["res"] == "unresolved"
    files = payload["files"]
    assert isinstance(files, list)
    file_index = hypothesis["f"]
    assert isinstance(file_index, int)
    assert files[file_index] == "app/loose.py"


def test_unresolved_outgoing_calls_keep_their_target_name(tmp_path: Path) -> None:
    index, workspace = _service_index(tmp_path)
    add_file(
        index,
        "app/extra.py",
        [make_symbol("py:extra", "extra", "app/extra.py", line=1)],
        [
            make_reference(
                "r-out-unresolved",
                from_symbol_id="py:method",
                to_symbol_id=None,
                from_file_path="app/service.py",
                to_name="mystery_call",
                resolution=ResolutionMethod.UNRESOLVED,
                line=11,
            )
        ],
    )
    payload = _inspect(index, workspace, (symbol_handle("py:method"),))

    symbols = payload["symbols"]
    assert isinstance(symbols, list)
    callees = symbols[0]["callees"]
    unresolved = [group for group in callees if group.get("n") == "mystery_call"]
    assert len(unresolved) == 1
    assert "h" not in unresolved[0]
    site = decode_site(payload["site_fields"], unresolved[0]["sites"][0])
    assert site["res"] == "unresolved"


def test_group_and_site_caps_stay_visible(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    index = build_index(tmp_path)
    hub = make_symbol("py:hub", "hub", "app/hub.py", line=1, end_line=2)
    add_file(index, "app/hub.py", [hub])
    for i in range(15):
        caller_id = f"py:caller-{i:02d}"
        relations = [
            make_reference(
                f"r-{i:02d}-{j}",
                from_symbol_id=caller_id,
                to_symbol_id="py:hub",
                from_file_path=f"app/callers/mod{i:02d}.py",
                resolution=ResolutionMethod.EXACT,
                line=j + 1,
            )
            for j in range(5)
        ]
        add_file(
            index,
            f"app/callers/mod{i:02d}.py",
            [make_symbol(caller_id, f"caller_{i:02d}", f"app/callers/mod{i:02d}.py", line=1)],
            relations,
        )

    payload = _inspect(index, workspace, (symbol_handle("py:hub"),), token_budget=4000)

    symbols = payload["symbols"]
    assert isinstance(symbols, list)
    entry = symbols[0]
    callers = entry["callers"]
    assert len(callers) == 12
    assert all(len(group["sites"]) <= 3 for group in callers)
    assert all(group["more"] == 2 for group in callers)
    assert entry["in_total"] == 75
    assert entry["in_omitted"] == 75 - 12 * 3
    coverage = payload["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["relations_omitted"] > 0


def test_source_truncation_is_reported(tmp_path: Path) -> None:
    workspace = _workspace(tmp_path)
    index = build_index(tmp_path)
    wide = make_symbol("py:wide", "wide", "app/wide.py", line=1, end_line=90)
    add_file(index, "app/wide.py", [wide])
    _write_source(workspace, "app/wide.py", 90)

    payload = _inspect(index, workspace, (symbol_handle("py:wide"),))

    symbols = payload["symbols"]
    assert isinstance(symbols, list)
    src = symbols[0]["src"]
    assert src["truncated"] is True
    assert len(str(src["text"]).splitlines()) == 40
    coverage = payload["coverage"]
    assert isinstance(coverage, dict)
    assert coverage["source_truncated"] == [symbol_handle("py:wide")]


def test_symbol_count_bounds_are_value_errors(tmp_path: Path) -> None:
    index, workspace = _service_index(tmp_path)
    with pytest.raises(ValueError, match="1-8 symbols"):
        inspect_symbols(index, InspectRequest(symbols=()), workspace_root=workspace)
    with pytest.raises(ValueError, match="1-8 symbols"):
        inspect_symbols(
            index,
            InspectRequest(symbols=tuple(f"py:{i}" for i in range(9))),
            workspace_root=workspace,
        )


def test_inspection_is_byte_deterministic(tmp_path: Path) -> None:
    index, workspace = _service_index(tmp_path)
    request = InspectRequest(symbols=(symbol_handle("py:method"), "py:helper"))
    first = inspect_symbols(index, request, workspace_root=workspace)
    second = inspect_symbols(index, request, workspace_root=workspace)
    assert first == second


def test_cross_area_caller_handle_survives_default_budget_and_round_trips(
    tmp_path: Path,
) -> None:
    """A returned relation handle is a first-class follow-up inspection input.

    The managed workflow closes open facets by inspecting handles taken from
    `callers`/`callees` groups, so a cross-area caller must keep its handle under the
    default budget and that handle must resolve in a second call.
    """
    workspace = _workspace(tmp_path)
    index = build_index(tmp_path)
    target = make_symbol("py:process", "process", "app/core/process.py", line=3)
    cross_caller = make_symbol("py:schedule", "schedule", "app/jobs/schedule.py", line=5)
    local_callers = [
        make_symbol(f"py:local{i}", f"local_caller_{i}", f"app/core/local{i}.py", line=2)
        for i in range(4)
    ]
    add_file(index, "app/core/process.py", [target])
    add_file(
        index,
        "app/jobs/schedule.py",
        [cross_caller],
        [
            make_reference(
                "r-cross",
                from_symbol_id="py:schedule",
                to_symbol_id="py:process",
                from_file_path="app/jobs/schedule.py",
                resolution=ResolutionMethod.EXACT,
                line=6,
            )
        ],
    )
    for i, caller in enumerate(local_callers):
        add_file(
            index,
            caller.file_path,
            [caller],
            [
                make_reference(
                    f"r-local{i}",
                    from_symbol_id=caller.id,
                    to_symbol_id="py:process",
                    from_file_path=caller.file_path,
                    resolution=ResolutionMethod.EXACT,
                    line=3,
                )
            ],
        )
    _write_source(workspace, "app/core/process.py", 10)
    _write_source(workspace, "app/jobs/schedule.py", 10)

    first = _inspect(index, workspace, (symbol_handle("py:process"),))
    callers = first["symbols"][0]["callers"]
    assert isinstance(callers, list)
    cross_groups = [group for group in callers if group.get("n") == "schedule"]
    assert cross_groups, "the cross-area caller group must survive the default budget"
    follow_up_handle = cross_groups[0].get("h")
    assert isinstance(follow_up_handle, str)

    second = _inspect(index, workspace, (follow_up_handle,))
    assert not second.get("missing")
    followed = second["symbols"][0]
    assert followed["n"] == "schedule"
    assert followed["h"] == follow_up_handle


def test_tight_budget_degrades_honestly(tmp_path: Path) -> None:
    index, workspace = _service_index(tmp_path)
    result = inspect_symbols(
        index,
        InspectRequest(
            symbols=(symbol_handle("py:method"), symbol_handle("py:service")),
            token_budget=1,
        ),
        workspace_root=workspace,
    )
    payload = json.loads(result)
    assert len(result) <= 500 * CHARS_PER_TOKEN
    if "payload_complete" in payload:
        assert payload["payload_complete"] is False or payload["budget"]["complete"] is True


def test_group_order_preserves_best_site_and_prioritizes_fully_hidden_groups(
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    index = build_index(tmp_path)
    path = "service.py"
    source = make_symbol("source", "source", path, end_line=90)
    targets = [
        make_symbol(name, name, path, line=100 + i * 3)
        for i, name in enumerate(("mixed", "late", "early", "visible"))
    ]
    # The best mixed site is hidden, but another site is visible in the first window.
    sites = [
        ("a", "mixed", 2, ResolutionMethod.SCOPED),
        ("b", "late", 71, ResolutionMethod.EXACT),
        ("c", "visible", 3, ResolutionMethod.EXACT),
        ("d", "mixed", 60, ResolutionMethod.EXACT),
        ("e", "early", 68, ResolutionMethod.EXACT),
    ]
    edges = [
        make_reference(
            key,
            from_symbol_id="source",
            to_symbol_id=target,
            from_file_path=path,
            to_file_path=path,
            line=line,
            resolution=resolution,
        )
        for key, target, line, resolution in sites
    ]
    add_file(index, path, [source, *targets], edges)
    _write_source(workspace, path, 120)
    data = _inspect(index, workspace, (symbol_handle("source"),))
    groups = data["symbols"][0]["callees"]
    assert [g["n"] for g in groups] == ["early", "late", "visible", "mixed"]
    assert [decode_site(data["site_fields"], s)["l"] for s in groups[-1]["sites"]] == [60, 2]


def test_inspection_only_loads_selected_callee_groups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    index = build_index(tmp_path)
    path = "service.py"
    source = make_symbol("source", "source", path, end_line=32)
    targets = [make_symbol(f"t{i}", f"worker{i}", path, line=50 + i * 3) for i in range(16)]
    edges = [
        make_reference(
            f"ref{i}",
            from_symbol_id=source.id,
            to_symbol_id=target.id,
            from_file_path=path,
            to_file_path=path,
            line=i + 2,
        )
        for i, target in enumerate(targets)
    ]
    add_file(index, path, [source, *targets], edges)
    _write_source(workspace, path, 100)
    loaded: list[str] = []
    original = ReadProjections.get_symbols_by_ids

    def capture(reads: ReadProjections, symbol_ids: Sequence[str]) -> dict[str, Symbol]:
        loaded.extend(symbol_ids)
        return original(reads, symbol_ids)

    monkeypatch.setattr(ReadProjections, "get_symbols_by_ids", capture)
    result = _inspect(index, workspace, (symbol_handle(source.id),))["symbols"][0]
    assert sorted(loaded) == sorted(t.id for t in targets[:12])
    assert [g["n"] for g in result["callees"]] == [t.name for t in targets[:12]]
    assert result["out_total"] == 16 and result["out_omitted"] == 4


@pytest.mark.parametrize("extra", [(), ("py:service",), ("py:service", "py:helper")])
@pytest.mark.parametrize("focus", ["default", "source"])
def test_compact_keeps_evidence_and_skips_structure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra: tuple[str, ...], focus: InspectFocus
) -> None:
    index, workspace = _service_index(tmp_path)
    keys = (symbol_handle("py:method"), *extra)
    full = _inspect(index, workspace, keys)
    assert full["symbols"][0]["parent"]
    if extra:
        assert full["symbols"][1]["children"]

    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Compact mode should not read file rosters")

    monkeypatch.setattr(ReadProjections, "top_level_symbols_by_paths", unexpected)
    request = InspectRequest(keys, mode="compact", focus=focus)
    raw = inspect_symbols(index, request, workspace_root=workspace)
    assert len(raw) <= request.token_budget * CHARS_PER_TOKEN
    compact = decode_inspection(raw)
    assert compact["coverage"] == dict(full["coverage"], scope="compact-one-hop")
    assert "status" not in compact
    for original, reduced in zip(full["symbols"], compact["symbols"], strict=True):
        structure = {
            "parent",
            "siblings",
            "siblings_omitted",
            "children",
            "children_total",
            "class_peers",
        }
        assert reduced == {k: v for k, v in original.items() if k not in structure}


def test_compact_reports_missing_endpoint_and_rejects_stale_source(tmp_path: Path) -> None:
    index, workspace = _service_index(tmp_path)
    sync_disk_hashes(index, workspace)
    (workspace / "app/service.py").write_text("changed")
    handle = symbol_handle("py:method")
    request = InspectRequest((handle, "gone"), mode="compact")
    result = json.loads(inspect_symbols(index, request, workspace_root=workspace))
    assert result["missing"] == ["gone"]
    assert result["coverage"]["source_stale"] == [handle]
    assert "src" not in result["symbols"][0]


def test_compact_requires_one_to_three_plain_selectors() -> None:
    token = "c_" + "A" * 22 + "@3:1234567890abcdef"
    for symbols in ((), (token,), ("a", "b", "c", "d"), ("a", token), ("a", "b", token)):
        with pytest.raises(ValueError, match="compact"):
            InspectRequest(symbols, mode="compact")


def test_shared_siblings_follow_returned_order_and_preserve_omissions(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    index = build_index(tmp_path)
    for file in ("a.py", "b.py"):
        top = [make_symbol(f"{file}-{i}", f'β"{i}', file, line=i + 1) for i in range(12)]
        members = [
            make_symbol(f"{file}-{i}", str(i), file, line=i + 1, container_id=top[0].id)
            for i in range(12, 15)
        ]
        add_file(index, file, [*top, *members])
    for keys in (
        ("missing", "b.py-12", "a.py-14", "a.py-13", "a.py-12"),
        ("a.py-12", "a.py-13", "b.py-12", "a.py-14"),
    ):
        for limit in (500, 1000, 1400, 2400, 4000):
            control = inspect_symbols(
                index, InspectRequest(keys, token_budget=limit), workspace_root=root
            )
            packed = inspect_symbols(
                index,
                InspectRequest(keys, token_budget=limit, share_siblings=True),
                workspace_root=root,
            )
            assert len(packed) <= len(control) <= limit * CHARS_PER_TOKEN
            plain = json.loads(control)
            page = json.loads(packed)
            entries = page["symbols"]
            refs = 0
            owners = {i for i, e in enumerate(entries) if isinstance(e.get("siblings"), list)}
            for i, entry in enumerate(entries):
                if isinstance(ref := entry.get("siblings"), dict):
                    owner = ref["from"]
                    assert 0 <= owner < i and entries[owner]["f"] == entry["f"]
                    assert owner in owners
                    entry["siblings"] = entries[owner]["siblings"]
                    refs += 1
            if limit == 4000:
                assert refs == 2 and all(s["siblings_omitted"] == 2 for s in entries)
            if refs:
                assert page["budget"]["estimated_tokens"] == (len(packed) + 3) // 4
                page["budget"]["estimated_tokens"] = plain["budget"]["estimated_tokens"]
                assert page == plain
            else:
                assert packed == control


def test_sibling_sharing_skips_different_lists_and_single_symbols(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    root = _workspace(tmp_path)
    add_file(index, "a.py", [make_symbol(str(i), str(i), "a.py", line=i + 1) for i in range(5)])
    for keys in (("0",), ("0", "1"), ("1", "0", "2")):
        control = inspect_symbols(index, InspectRequest(keys), workspace_root=root)
        assert (
            inspect_symbols(index, InspectRequest(keys, share_siblings=True), workspace_root=root)
            == control
        )


def test_shared_sibling_estimate_handles_a_shorter_digit_count() -> None:
    from synapse.core.navigation import inspection
    from synapse.core.navigation.budget import estimate_tokens, serialize

    siblings = [{"h": "h", "n": 'β"\\', "l": 1}]
    first = {"f": 0, "siblings": siblings}
    second: dict[str, object] = {"f": 0, "siblings": {"from": 0}}
    payload: dict[str, object] = {
        "symbols": [first, second],
        "budget": {"estimated_tokens": 1000},
        "padding": "",
    }
    # The packed payload spans 3,993 characters before the estimate loses a digit.
    payload["padding"] = "x" * (3993 - len(serialize(payload)))
    second["siblings"] = siblings
    baseline = serialize(payload)
    packed = inspection._share_siblings(payload, baseline)
    assert len(packed) == 3992
    assert json.loads(packed)["budget"]["estimated_tokens"] == estimate_tokens(packed)


@pytest.mark.parametrize("file_count", [10, 11])
def test_relation_drops_match_full_render_across_file_index_widths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, file_count: int
) -> None:
    from synapse.core.navigation import inspection

    index = build_index(tmp_path)
    add_file(index, "target.py", [make_symbol("target", "target", "target.py")])
    for i in range(file_count - 1):
        path = f'long_"λ_{i}_{"x" * 60}.py'
        caller = make_symbol(f"id{i}", f"name_{i}", path)
        add_file(
            index,
            path,
            [caller],
            [
                make_reference(
                    f"ref{i}",
                    from_symbol_id=caller.id,
                    from_file_path=path,
                    to_symbol_id="target",
                    to_file_path="target.py",
                    usage_kind="declared-type",
                ),
                make_reference(
                    f"hyp{i}",
                    from_symbol_id=caller.id,
                    from_file_path=path,
                    to_symbol_id=None,
                    to_name="target",
                    resolution=ResolutionMethod.UNRESOLVED,
                    line=4,
                ),
            ],
        )

    def render() -> list[str]:
        return [
            inspect_symbols(
                index,
                InspectRequest(symbols=("target",), token_budget=budget),
                workspace_root=tmp_path,
            )
            for budget in (500, 550, 600, 650, 700, 800, 2400)
        ]

    actual = render()
    assert len(json.loads(actual[-1])["files"]) == file_count
    dropped = json.loads(actual[0])["budget"]["dropped"]
    assert dropped["hypothesis"] and dropped["ref-group"]
    monkeypatch.setattr(inspection, "_relation_savings_bound", lambda *_: None)
    assert actual == render()
