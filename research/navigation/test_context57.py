"""Safety boundaries for offline source-only gap hints."""

import json
from pathlib import Path
from typing import Any

import pytest

from research.navigation.context57 import overload_page, site_excerpt
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_file_path
from tests.core.navigation.builders import add_file, build_index, make_symbol


def test_gap_excerpt_is_bounded_verified_and_never_binds_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    root = tmp_path / "project"
    root.mkdir()
    path = root / "example.py"
    line = "    λ = unresolved()"
    path.write_bytes(("def run():\r\n" + line + "\r\n    return λ\r\n").encode())
    index_workspace(root, force=True)
    with SymbolIndex(db_file_path(root)).read_session() as reads:
        (caller,) = reads.get_definition("run")
        lead: dict[str, Any] = {
            "caller": {"h": symbol_handle(caller.id)},
            "site": [2, line.encode().index(b"unresolved") + 1],
            "same_name": 1,
            "candidate": {"name": "unresolved", "h": "never-expose"},
        }
        raw = site_excerpt(reads, root, lead, radius=0)
        assert raw and "never-expose" not in raw
        hint = json.loads(raw)
        assert hint["status"] == "not-found" and not hint["coverage"]["exhaustive"]
        assert hint["text"] == line and hint["first"] == 2
        wider = site_excerpt(reads, root, lead, radius=1)
        assert wider and json.loads(wider)["text"] == path.read_text(encoding="utf-8").rstrip()
        for change in (
            {"site": [2, 1]},
            {"site": [4, 1]},
            {"same_name": 2},
            {"caller": {"h": "invalid"}},
        ):
            assert site_excerpt(reads, root, lead | change, radius=0) is None
        path.write_bytes(b"def run(): pass")
        assert site_excerpt(reads, root, lead, radius=0) is None


def test_overload_page_returns_bounded_ordered_exact_matches(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    path = "a.py"
    symbols = [
        make_symbol(f"f{i}", "visit", path, line=i, signature="x" * 90) for i in range(75, 0, -1)
    ]
    add_file(index, path, [make_symbol("other", "visitor", path), *symbols])
    with index.read_session() as reads:
        raw = overload_page(reads, path, "visit")
        assert len(raw) <= 3200 and raw == overload_page(reads, path, "visit")
        page = json.loads(raw)
        rows = page["rows"]
        assert 0 < len(rows) < 75
        assert page["coverage"]["total"] == 75
        assert page["coverage"]["omitted"] == 75 - len(rows)
        assert rows == [[symbol_handle(f"f{i}"), i, "x" * 64] for i in range(1, len(rows) + 1)]
