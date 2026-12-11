import json

import pytest

from research.inspect_replay import compact_sites, expand_sites, measure


@pytest.mark.parametrize("key", ["callers", "callees", "refs_in", "refs_out"])
def test_site_table_round_trip(key: str) -> None:
    site = {"l": 8, "res": "scoped", "conf": "high", "use": "invocation", "f": 0}
    original = {"symbols": [{key: [{"sites": [site, site], "more": 5}]}], "files": ["Δ.py"]}
    packed = compact_sites(json.dumps(original))
    assert json.loads(packed)["symbols"][0][key][0]["sites"][0] == [
        0,
        8,
        "scoped",
        "high",
        "invocation",
    ]
    assert expand_sites(packed) == original


@pytest.mark.parametrize("site", [{"f": 0}, {"f": 0, "future": True}])
def test_partial_or_unknown_sites_preserve_original(site: dict[str, object]) -> None:
    raw = json.dumps({"symbols": [{"callers": [{"sites": [site]}]}]})
    assert compact_sites(raw) == raw


def test_measure_requires_both_paths_on_the_same_symbol() -> None:
    raw = json.dumps(
        {
            "files": ["src/a", "tests/b"],
            "budget": {"estimated_tokens": 15},
            "symbols": [
                {"callers": [{"f": 0}]},
                {"callers": [{"f": 1}]},
                {"callers": [{"f": 0}, {"f": 1}]},
            ],
        }
    )
    stats = measure([raw], len)
    assert stats["with_both"] == 1
    assert stats["with_src"] == stats["with_tests"] == 2
    assert stats["tokens"] == stats["packed_tokens"] == len(raw)


def test_packed_measure_handles_partial_sites_and_hypotheses() -> None:
    partial = {"f": 0, "conf": "low"}
    original = {
        "files": ["app.py"],
        "symbols": [{"refs_out": [{"sites": [partial]}], "hypotheses": [partial]}],
        "budget": {"estimated_tokens": 40},
        "coverage": {"relations_returned": 1},
    }
    packed = compact_sites(json.dumps(original))
    assert json.loads(packed)["symbols"][0]["hypotheses"] == [[0, None, None, "low", None]]
    assert expand_sites(packed) == original
    stats = measure([packed], len)
    assert stats["tokens"] == stats["packed_tokens"] == len(packed)
    assert stats["expanded_tokens"] == len(json.dumps(original, separators=(",", ":")))
    assert stats["relation_sites"] == stats["hypotheses"] == 1
