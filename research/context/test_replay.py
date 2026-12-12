"""Check the sibling ordering and the paired evidence comparison."""

from pathlib import Path

import pytest

from research.context.replay import Payload, compare_evidence, nearest_siblings, paired_inspect
from research.inspect_replay import expand_sites
from synapse.core.index import symbol_handle
from synapse.core.models import SymbolKind
from tests.core.navigation.builders import add_file, build_index, make_symbol


def test_candidate_keeps_nearest_top_level_nonimports_and_exact_omissions(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    path = "app.py"
    anchor = make_symbol("anchor", "anchor", path, line=10)
    add_file(
        index,
        path,
        [
            anchor,
            make_symbol("earlier-b", "earlier_b", path, line=8),
            make_symbol("earlier-a", "earlier_a", path, line=8),
            make_symbol("later", "later", path, line=12),
            make_symbol("far", "far", path, line=15),
            make_symbol("import", "imported", path, kind=SymbolKind.IMPORT, line=9),
            make_symbol("nested", "nested", path, line=11, container_id="anchor"),
        ],
    )
    add_file(index, "other.py", [make_symbol("other", "other", "other.py", line=10)])
    with index.read_session() as reads:
        assert [peer.id for peer in nearest_siblings(reads, anchor)] == [
            "earlier-a",
            "earlier-b",
            "later",
        ]
    baseline, candidate = [
        expand_sites(raw) for raw in paired_inspect(index, tmp_path, (symbol_handle(anchor.id),))
    ]
    assert len(baseline["symbols"][0]["siblings"]) == 5
    assert candidate["symbols"][0]["siblings_omitted"] == 2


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
    assert compare_evidence(baseline, candidate, ("main",)) == 0


def test_dropped_duplicate_site_is_a_regression() -> None:
    baseline = _payload(["main.py", "lib.py"], 2, "def run():")
    candidate = _payload(["lib.py", "main.py"], 1, "def run():")
    with pytest.raises(ValueError, match="lost relation sites"):
        compare_evidence(baseline, candidate, ("main",))


def test_partial_source_line_is_a_regression() -> None:
    baseline = _payload(["main.py", "lib.py"], 2, "def run():")
    candidate = _payload(["main.py", "lib.py"], 2, "def run()")
    with pytest.raises(ValueError, match="lost source prefix"):
        compare_evidence(baseline, candidate, ("main",))
