"""Check incremental parity and cross-language fan-out with both resolution paths."""

import json
from pathlib import Path

import pytest

from research.engine.dependencies49 import replay


@pytest.mark.parametrize("size", [2, 18])
def test_shared_name_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], size: int
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    replay(workspace, size, 0)
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [row["parses"] for row in rows] == [size, size, size, size, 0, 0]
    assert rows[2]["targets"] == {"alt.py": size}
    assert rows[3]["targets"] == {"api.py": size}
