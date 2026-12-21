from collections import Counter
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from research.navigation.native34 import Case, labels, score, validate


def test_frozen_labels() -> None:
    raw = Path(__file__).with_name("coverage34.tsv").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "7124a51c03ab850903bb59f846361f6a06be44f5554581a3719b499a85ffc3d9"
    )
    rows = labels()
    assert len({(c.language, c.caller, c.target) for c in rows}) == len(rows)
    assert all(c.caller != c.target for c in rows)
    counts = Counter(c.language for c in rows if c.sites != "-")
    assert counts == {"go": 48, "rust": 46, "csharp": 14, "typescript": 14, "python": 14}
    assert Counter(c.language for c in rows if c.sites == "-") == dict.fromkeys(counts, 2)


def test_witness_is_a_byte_position(tmp_path: Path) -> None:
    package = tmp_path / "idna"
    package.mkdir()
    (package / "a.py").write_text("def f():\n    'π'; g()\ndef g(): pass\n")
    case = Case("python", "ordinary", "a.py:1:f", "a.py:3:g", "2:11")
    validate(tmp_path, case)
    with pytest.raises(AssertionError):
        validate(tmp_path, replace(case, sites="2:10"))


def test_direct_path_requires_matching_site() -> None:
    case = labels()[0]
    keys = ["caller", "target"]
    hop = {"res": "backend", "line": 33, "column": 15, "file": "dce.go"}
    page: dict[str, Any] = {"status": "found", "nodes": [{"h": h} for h in keys], "hops": [hop]}
    assert score(case, keys, page, True) == "hit"
    assert score(replace(case, sites="-"), keys, page, True) == "wrong"
    hop["column"] = 16
    assert score(case, keys, page, True) == "wrong"
    hop.pop("column")
    hop["res"] = "exact"
    assert score(case, keys, page, False) == "hit"
    hop["file"] = "other.go"
    assert score(case, keys, page, False) == "wrong"
    page["nodes"].insert(1, {"h": "via"})
    page["hops"].append(hop)
    assert score(case, keys, page, False) == "indirect"
    assert score(case, keys, {"status": "not-found"}, False) == "miss"
