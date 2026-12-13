"""Regression checks for the post-miss candidate."""

import json
from pathlib import Path
from unittest.mock import patch

from research.benchmarks.trial64 import TRIAL, excerpt, response
from synapse.core.index import hash_source
from tests.core.navigation.builders import make_symbol


def test_excerpt_uses_verified_absolute_line_and_rejects_stale_bytes(tmp_path: Path) -> None:
    path = tmp_path / "a.py"
    symbol = make_symbol("a", "a", path.name, line=2, end_line=4)
    path.write_bytes(b"\ndef a():\n\n    invoke()\n")
    digest = hash_source(path.read_bytes())
    assert excerpt(tmp_path, symbol, digest, 4) == "4|invoke()"
    assert excerpt(tmp_path, symbol, digest, 3) is None
    assert excerpt(tmp_path, symbol, digest, 1) is None
    path.write_bytes(b"\ndef a():\n\n    changed()\n")
    assert excerpt(tmp_path, symbol, digest, 4) is None


def test_three_way_rotation_and_optional_hint_preserve_the_miss() -> None:
    for task in range(1, 4):
        assert {TRIAL.arm(s, task) for s in TRIAL.sessions} == {"full", "compact", "marked"}
    full = dict(
        files=["a"],
        group_fields=[],
        site_fields=[],
        symbols=[dict(h="a"), dict(h="b")],
        coverage=dict(extraction=[]),
        payload_complete=True,
    )
    case = dict(root=".", full=full, question="why")
    compact = json.loads(response(case, "compact", 1, "show", []))
    with patch(
        "research.benchmarks.trial64.hint", return_value=dict(src="64|x()", res="ambiguous")
    ):
        marked = json.loads(response(case, "marked", 1, "show", []))
    assert marked["evidence"].pop("candidate") == dict(src="64|x()", res="ambiguous")
    assert marked == compact and compact["status"] == "not-found"
    assert json.loads(response(case, "marked", 1, "full", [])) == full
    with patch("research.benchmarks.trial64.hint", return_value=dict(src="x" * 9600)):
        assert json.loads(response(case, "marked", 1, "show", [])) == compact


def test_lookup_arms_change_only_orientation() -> None:
    from research.benchmarks.lookup64 import TRIAL as lookup

    case = dict(root=".", orient='{"matches":[]}', orient_args=[], question="?")
    for task in range(1, 5):
        assert {lookup.arm(s, task) for s in lookup.sessions} == {"compact", "qualified"}
    with patch("research.benchmarks.lookup64.qualify", return_value='{"q":1}') as label:
        assert json.loads(lookup.reply(case, "qualified", 1, "show", []))["evidence"] == {"q": 1}
        assert json.loads(lookup.reply(case, "compact", 1, "show", []))["evidence"] == {
            "matches": []
        }
        with patch("research.benchmarks.lookup64.reply", return_value="{}"):
            assert lookup.reply(case, "qualified", 1, "inspect", ["x"]) == "{}"
        label.assert_called_once()
