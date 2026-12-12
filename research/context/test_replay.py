"""Check sibling ordering, omission counts and retained inspection evidence."""

from pathlib import Path

import pytest

from research.context.replay import (
    Declaration,
    Inspection,
    Payload,
    compare_evidence,
    inspect_arm,
    sibling_counts,
)
from research.inspect_replay import expand_sites
from synapse.core.index import symbol_handle
from synapse.core.models import SymbolKind
from tests.core.navigation.builders import add_file, build_index, make_reference, make_symbol


def test_sibling_arms_keep_order_and_exact_omissions(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    path = "app.py"
    anchor = make_symbol("anchor", "anchor", path, line=20)
    add_file(
        index,
        path,
        [
            anchor,
            make_symbol("tied-b", "tied_b", path, line=16),
            make_symbol("tied-a", "tied_a", path, line=16),
            make_symbol("related", "related", path, line=21),
            make_symbol("class", "peer_class", path, kind=SymbolKind.CLASS, line=19),
            make_symbol("first-import", "first", path, kind=SymbolKind.IMPORT, line=2),
            make_symbol("second-import", "second", path, kind=SymbolKind.IMPORT, line=3),
            make_symbol("nearer-import", "nearer", path, kind=SymbolKind.IMPORT, line=18),
            make_symbol("nearest-import", "nearest", path, kind=SymbolKind.IMPORT, line=22),
            make_symbol("nested", "nested", path, line=20, container_id=anchor.id),
        ],
        [
            make_reference(
                "relation",
                from_symbol_id=anchor.id,
                to_symbol_id="related",
                from_file_path=path,
                to_file_path=path,
                to_name="related",
                line=21,
            ),
        ],
    )
    add_file(index, "other.py", [make_symbol("other", "other", "other.py", line=20)])
    handle = symbol_handle(anchor.id)
    baseline = inspect_arm(index, tmp_path, (handle,), "baseline")
    nearest = inspect_arm(index, tmp_path, (handle,), "nearest")
    mixed = inspect_arm(index, tmp_path, (handle,), "mixed")
    structural = inspect_arm(index, tmp_path, (handle,), "structural")

    assert baseline.relation_ids[handle] == {"related"}
    for run, ids in (
        (
            baseline,
            [
                "first-import",
                "second-import",
                "tied-a",
                "tied-b",
                "nearer-import",
                "class",
                "related",
                "nearest-import",
            ],
        ),
        (nearest, ["class", "related", "tied-a"]),
        (mixed, ["class", "first-import", "related", "second-import", "tied-a"]),
        (structural, ["tied-a", "nearer-import", "tied-b", "nearest-import", "class"]),
    ):
        symbol = expand_sites(run.raw)["symbols"][0]
        expected = [symbol_handle(id_) for id_ in ids]
        assert [peer["h"] for peer in symbol["siblings"]] == expected
        assert run.selected_siblings[handle] == expected
        assert symbol.get("siblings_omitted", 0) == 8 - len(ids)


def test_mixed_uses_available_import_slots_when_non_imports_run_out(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    path = "app.py"
    anchor = make_symbol("anchor", "anchor", path, line=10)
    add_file(
        index,
        path,
        [
            anchor,
            make_symbol("first", "first", path, kind=SymbolKind.IMPORT, line=1),
            make_symbol("second", "second", path, kind=SymbolKind.IMPORT, line=2),
            make_symbol("third", "third", path, kind=SymbolKind.IMPORT, line=3),
        ],
    )
    handle = symbol_handle(anchor.id)
    run = inspect_arm(index, tmp_path, (handle,), "mixed")

    assert run.selected_siblings[handle] == [symbol_handle("first"), symbol_handle("second")]
    assert expand_sites(run.raw)["symbols"][0]["siblings_omitted"] == 1


def test_relation_overlap_is_post_budget_and_independent_of_batch_repeats() -> None:
    handles = ("first", "second")
    rows = [
        Declaration(name, name, "app.py", name, "function", line, None)
        for line, name in enumerate(("first", "second", "shared"), start=1)
    ]
    declarations = {row.handle: row for row in rows}
    run = Inspection(
        "",
        {"first": ["second", "shared"], "second": ["first", "shared"]},
        {"first": {"shared"}, "second": {"shared"}},
    )
    payload = {
        "symbols": [
            {
                "h": "first",
                "siblings": [{"h": "second"}, {"h": "shared"}],
                "callees": [{"h": "shared"}],
                "refs_out": [{"h": "shared"}],
            },
            {"h": "second", "siblings": [{"h": "first"}, {"h": "shared"}]},
        ],
    }
    counts = sibling_counts(payload, run, handles, declarations, {"app.py": rows}, "baseline")

    assert counts["relation_overlap"] == 1
    assert counts["duplicate_siblings"] == 1


def _payload(files: list[str], copies: int, prefix: str) -> Payload:
    f = files.index("main.py")
    other = files.index("lib.py")
    site = {"f": f, "l": 3, "res": "scoped", "conf": "high", "use": "invocation"}
    return {
        "files": files,
        "symbols": [
            {
                "h": "main",
                "callees": [{"h": "lib", "n": "lib", "f": other, "l": 1, "sites": [site] * copies}],
                "hypotheses": [{"f": f, "l": 8, "conf": "low"}],
                "src": {"lines": [1, len(prefix.splitlines())], "text": prefix},
            }
        ],
    }


def test_reordered_file_table_preserves_sites_and_extended_source_prefix() -> None:
    baseline = _payload(["main.py", "lib.py"], 2, "def run():")
    candidate = _payload(["lib.py", "main.py"], 2, "def run():\n    pass")
    assert compare_evidence(baseline, candidate, ("main",), "mixed").total() == 0


def test_dropped_duplicate_site_is_a_regression() -> None:
    baseline = _payload(["main.py", "lib.py"], 2, "def run():")
    candidate = _payload(["main.py", "lib.py"], 1, "def run():")
    with pytest.raises(ValueError, match="lost relation sites"):
        compare_evidence(baseline, candidate, ("main",), "mixed")


def test_dropped_hypothesis_is_a_regression() -> None:
    baseline = _payload(["main.py", "lib.py"], 2, "def run():")
    candidate = _payload(["main.py", "lib.py"], 2, "def run():")
    baseline["symbols"][0]["hypotheses"] *= 2
    with pytest.raises(ValueError, match="lost hypotheses"):
        compare_evidence(baseline, candidate, ("main",), "mixed")


def test_partial_source_line_is_a_regression() -> None:
    baseline = _payload(["main.py", "lib.py"], 2, "def run():")
    candidate = _payload(["main.py", "lib.py"], 2, "def run()")
    with pytest.raises(ValueError, match="lost source prefix"):
        compare_evidence(baseline, candidate, ("main",), "mixed")
