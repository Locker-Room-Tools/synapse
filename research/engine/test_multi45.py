"""Regression checks for the local multilingual warm edit replay."""

import json
from pathlib import Path

import pytest

from research.engine.multi45 import replay


@pytest.mark.parametrize("repeat", [0, 2])
def test_probe_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], repeat: int
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    target = root / "core.py"
    source = b"def f(name, incomplete):\n    return name.startswith(incomplete)\n"
    target.write_bytes(source)

    replay("click", root, repeat)
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert target.read_bytes() == source
    if repeat:
        assert [row["state"] for row in rows] == ["body", "add", "remove", "restore"] * repeat
        assert all("wall" in row and "cpu" in row and "counts" not in row for row in rows)
    else:
        stats, body, add, remove, restore = rows
        assert stats["files"] == stats["symbols"] == 1
        assert add["counts"]["symbols_insert"] >= 1
        assert remove["counts"]["symbols_delete"] >= 1
        assert body["hashes"] == remove["hashes"]
        assert body["hashes"]["fts"] != add["hashes"]["fts"]
        assert body["hashes"]["relations"] != restore["hashes"]["relations"]
