import json
from pathlib import Path

import pytest

from research.navigation.known_sites import compare
from research.navigation.pilot import (
    END,
    START,
    USES,
    WIRE_LIMIT,
    make_fixture,
    open_direct,
    open_sequential,
)
from synapse.core.index import hash_source, symbol_handle


@pytest.mark.parametrize(
    ("target", "expected", "minimum_requests"),
    [
        (START, "def example():", 1),
        (8, USES[8], 1),
        (580, USES[580], 3),
        (END, "    return value", 3),
    ],
)
def test_direct_matches_sequential(
    tmp_path: Path, target: int, expected: str, minimum_requests: int
) -> None:
    index, symbol, digest = make_fixture(tmp_path)
    sequential = open_sequential(index, tmp_path, symbol, target)
    wire = open_direct(tmp_path, symbol, digest, target)
    direct = json.loads(wire)
    start, end = direct["lines"]
    lines = direct["text"].split("\n")
    assert sequential.line == lines[target - start] == expected
    assert sequential.requests >= minimum_requests
    assert sequential.response_chars >= len(wire)
    assert len(wire) <= WIRE_LIMIT
    assert direct["h"] == symbol_handle(symbol.id)
    assert direct["file"] == symbol.file_path
    assert START <= start <= target <= end <= END
    assert len(lines) == end - start + 1
    assert direct["omitted_before"] == start - START
    assert direct["omitted_after"] == END - end
    assert "# Before the symbol" not in direct["text"]
    assert "# After the symbol" not in direct["text"]


def test_overlapping_windows_recover_omissions(tmp_path: Path) -> None:
    _, symbol, digest = make_fixture(tmp_path)
    first = json.loads(open_direct(tmp_path, symbol, digest, 580))
    second = json.loads(open_direct(tmp_path, symbol, digest, 584))
    assert first["lines"] == [576, 584]
    assert second["lines"] == [580, 588]
    first_lines = first["text"].split("\n")
    second_lines = second["text"].split("\n")
    assert first_lines[-5:] == second_lines[:5]
    assert second_lines[-1] == "    value += 588"
    assert first["omitted_after"] - second["omitted_after"] == 4


@pytest.mark.parametrize("target", [0, START - 1, END + 1])
def test_bad_lines(tmp_path: Path, target: int) -> None:
    index, symbol, digest = make_fixture(tmp_path)
    with pytest.raises(ValueError, match="outside the symbol"):
        open_direct(tmp_path, symbol, digest, target)
    with pytest.raises(ValueError, match="outside the symbol"):
        open_sequential(index, tmp_path, symbol, target)


@pytest.mark.parametrize("stale", [False, True])
def test_unverified_source_is_rejected(tmp_path: Path, stale: bool) -> None:
    index, symbol, digest = make_fixture(tmp_path)
    source = tmp_path / symbol.file_path
    if stale:
        source.write_text("changed bytes\n", encoding="utf-8")
    else:
        source.unlink()
    with pytest.raises(ValueError, match="stale source" if stale else "source unavailable"):
        open_direct(tmp_path, symbol, digest, 8)
    with pytest.raises(ValueError, match="unavailable"):
        open_sequential(index, tmp_path, symbol, 8)


def test_source_exceeding_wire_limit_is_rejected(tmp_path: Path) -> None:
    _, symbol, _ = make_fixture(tmp_path)
    source = tmp_path / symbol.file_path
    data = source.read_bytes().replace(b"head_call()", b"x" * WIRE_LIMIT)
    source.write_bytes(data)
    with pytest.raises(ValueError, match="exceeds the wire limit"):
        open_direct(tmp_path, symbol, hash_source(data), 8)


@pytest.mark.parametrize(("target", "requests"), [(8, 1), (580, 4)])
def test_known_site_replay_counts_every_request(tmp_path: Path, target: int, requests: int) -> None:
    index, symbol, _ = make_fixture(tmp_path)
    row = compare(index, tmp_path, symbol.id, target)
    assert row["sequential_requests"] == requests
    assert row["direct_requests"] == 1
    assert row["line"] == target
