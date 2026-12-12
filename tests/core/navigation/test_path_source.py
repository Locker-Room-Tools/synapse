"""Opt-in path excerpts share verified bytes and fail independently of traversal."""

import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from synapse.core.index import SymbolIndex, hash_source
from synapse.core.navigation import InspectRequest, inspect_symbols, path_source
from synapse.core.navigation.preview import MAX_FILE_BYTES, read_bounded_source
from tests.core.navigation.builders import add_file, build_index, make_reference, make_symbol

pytestmark = pytest.mark.skipif(os.name != "posix", reason="requires descriptor-relative reads")
FILE = "sub/calls.py"
SOURCE = 'def a():\r\n    "é\u2028"; b()\r\n    def b():\r\n        c()\r\n'.encode()


def _graph(root: Path, data: bytes = SOURCE, column: int | None = 14) -> SymbolIndex:
    (root / FILE).parent.mkdir()
    (root / FILE).write_bytes(data)
    index = build_index(root)
    nodes = [
        replace(
            make_symbol(name, name, FILE, line=line, end_line=4), start_byte=0, end_byte=len(data)
        )
        for name, line in (("a", 1), ("b", 3), ("c", 4))
    ]
    edges = [
        replace(
            make_reference(
                target,
                from_symbol_id=caller,
                to_symbol_id=target,
                from_file_path=FILE,
                to_file_path=FILE,
                to_name=target,
                line=line,
            ),
            start_byte_col=col,
        )
        for caller, target, line, col in (("a", "b", 2, column), ("b", "c", 4, 9))
    ]
    add_file(index, FILE, nodes, edges, content_hash=hash_source(data))
    return index


def _inspect(index: SymbolIndex, root: Path, budget: int = 2400) -> dict[str, Any]:
    request = InspectRequest(("a", "c"), mode="path", focus="source", token_budget=budget)
    wire = inspect_symbols(index, request, workspace_root=root)
    assert len(wire) <= budget * 4
    result = json.loads(wire)
    assert isinstance(result, dict)
    assert result["status"] == "found"
    return result


def test_overlapping_windows_and_plain_search_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index = _graph(tmp_path)
    reads: list[Path] = []
    read = read_bounded_source

    def track(root: Path, file: Path) -> bytes:
        reads.append(file)
        return read(root, file)

    monkeypatch.setattr(path_source, "read_bounded_source", track)
    plain = InspectRequest(("a", "c"), mode="path")
    assert "src" not in json.loads(inspect_symbols(index, plain, workspace_root=tmp_path))
    assert not reads
    result = _inspect(index, tmp_path)
    assert reads == [Path(FILE)]
    assert result["src"] == [{"lines": [1, 4], "text": SOURCE.decode().removesuffix("\n")}]
    assert [hop["src"] for hop in result["hops"]] == [0, 0]
    assert [hop["column"] for hop in result["hops"]] == [14, 9]
    assert result["coverage"]["source_omitted"] == 0
    assert result["payload_complete"]
    via = InspectRequest(("a", "b", "c"), mode="path", focus="source")
    assert json.loads(inspect_symbols(index, via, workspace_root=tmp_path)) == result
    assert reads == [Path(FILE), Path(FILE)]


@pytest.mark.parametrize("column", [None, 0, -1, 12, 300])
def test_bad_byte_column_rejects_one_hop(tmp_path: Path, column: int | None) -> None:
    data = _inspect(_graph(tmp_path, column=column), tmp_path)
    assert data["hops"][0]["source_rejected"] == "invalid-site"
    assert data["hops"][1]["src"] == 0
    assert data["src"][0]["lines"] == [3, 4]
    assert data["coverage"]["source_omitted"] == 1
    assert not data["payload_complete"]


@pytest.mark.parametrize("change", ["stale", "link", "parent", "large", "malformed"])
def test_file_rejections_keep_route(tmp_path: Path, change: str) -> None:
    tail = {"large": b"x" * MAX_FILE_BYTES, "malformed": b"\xff"}.get(change, b"")
    index = _graph(tmp_path, SOURCE + tail)
    file = tmp_path / FILE
    if change == "stale":
        file.write_bytes(SOURCE + b"changed")
    elif change in ("link", "parent"):
        path = file if change == "link" else file.parent
        target = path.rename(tmp_path / "original")
        path.symlink_to(target)
    result = _inspect(index, tmp_path)
    reason = {"large": "source-too-large", "malformed": "malformed-source", "stale": "stale"}.get(
        change, "source-unavailable"
    )
    assert [hop["source_rejected"] for hop in result["hops"]] == [reason, reason]
    assert result["coverage"]["source_omitted"] == 2
    assert not result["src"] and not result["payload_complete"]


def test_drop_excerpts_before_route(tmp_path: Path) -> None:
    index = _graph(tmp_path, SOURCE.replace(b"c()", b"c()" + b"#" * 2500))
    data = _inspect(index, tmp_path, 500)
    assert data["budget"]["dropped"] == {"source": 1}
    assert data["coverage"]["source_omitted"] == 2
    assert len(data["hops"]) == 2 and "src" not in data
    assert not data["payload_complete"]
