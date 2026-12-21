import json
from pathlib import Path
from unittest.mock import patch

import pytest

from research.engine import watch06


@pytest.mark.parametrize(
    "page",
    [
        {"matches": [{"h": "handle", "n": "probe"}]},
        {"match_fields": ["n", "h", "in"], "matches": [["probe", "handle"]]},
    ],
)
def test_visibility_requires_exact_name_and_source(tmp_path: Path, page: dict[str, object]) -> None:
    raw = json.dumps({"symbols": [{"src": {"text": "def probe(): return 1\n"}}]})
    with (
        patch.object(watch06, "synapse_orient", return_value=json.dumps(page)),
        patch.object(watch06, "synapse_inspect", return_value=raw) as inspect,
    ):
        assert not watch06.visible(tmp_path, "pro", 1)
        inspect.assert_not_called()
        assert watch06.visible(tmp_path, "probe", 1)
        inspect.assert_called_once_with(symbols=["handle"], workspace_path=str(tmp_path))
        with pytest.raises(AssertionError):
            watch06.visible(tmp_path, "probe", 2)
