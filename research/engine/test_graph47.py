"""Regression checks for the local graph replay."""

import json
from pathlib import Path

import pytest

from research.engine.graph47 import replay


def test_replay_preserves_wide_caller_and_checks_multihop_witnesses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    target = root / "core.py"
    source = (
        "def end(): pass\ndef bridge(): end()\ndef start():\n"
        + "    unknown()\n" * 130
        + "    bridge()\n"
    )
    target.write_text(source)
    replay("click", root)

    assert target.read_text() == source
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [row["state"] for row in rows] == ["clean", "reversed", "append", "restore"]
    for row in rows:
        counts = row["counts"]
        assert row["pairs"] == counts["found"] == 3
        assert counts["wide"] == counts["distance_1"] == 2
        assert counts["distance_2"] == 1
        assert counts["hops"] == 4
        assert not counts.get("changed")


def test_replay_counts_misses_when_both_lists_exceed_the_scan_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "core.py").write_text(
        "def end(): pass\ndef start():\n"
        + "    unknown()\n" * 1024
        + "    end()\ndef other():\n"
        + "    end()\n" * 128
    )
    replay("click", root)

    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(rows) == 4
    for row in rows:
        counts = row["counts"]
        assert row["pairs"] == 2
        assert counts["both"] == counts["not-found"] == 1
        assert counts["found"] == counts["fanout"] == counts["fanin"] == 1
        assert not counts.get("changed")
