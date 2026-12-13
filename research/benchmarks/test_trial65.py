"""A miss must allow stopping without retrieving either endpoint body."""

import json
from unittest.mock import patch

from research.benchmarks.trial62 import Row
from research.benchmarks.trial65 import TRIAL, response


def test_miss_offers_optional_evidence_and_full_recovery() -> None:
    case = dict(
        full=dict(symbols=[dict(n="a", h="x", src="secret"), dict(n="b", h="y")]),
        miss=dict(status="not-found"),
        question="why",
    )
    for task in range(1, 7):
        assert {TRIAL.arm(session, task) for session in TRIAL.sessions} == {"standard", "choice"}
    for arm in ("standard", "choice"):
        page = json.loads(response(case, arm, 1, "show", []))
        assert page["evidence"] == case["miss"] and "secret" not in str(page)
        assert ("compact" in page["options"]) == (arm == "choice")
        assert json.loads(response(case, arm, 1, "full", [])) == case["full"]
    with patch("research.benchmarks.trial65.fallback", return_value='{"evidence":{"x":1}}'):
        assert json.loads(response(case, "choice", 1, "compact", [])) == {"x": 1}


def test_reject_competing_owners_and_prefer_existing_direct_hypothesis() -> None:
    from research.navigation.hints65 import reason
    from tests.core.navigation.builders import make_symbol

    owner = make_symbol(
        "s", "Create", "a.cs", line=51, end_line=69, qualified_name="X.TypeAccessor.Create"
    )
    start = {"callees": [[None, "TypeAccessor.Create"]]}
    end: Row = {"callers": [["h", "CreateNew"]]}
    full = {"files": ["a.cs"], "symbols": [start, end]}
    assert reason(full, owner, "CreateNew", False) == "supported"
    start["callees"] = [[None, "OtherType.Create"]]
    assert reason(full, owner, "CreateNew", False) == "bare-name"
    start["callees"] = [["other", "Create"]]
    assert reason(full, owner, "CreateNew", False) == "conflicting"
    start["callees"] = [[None, "TypeAccessor.Create"]]
    end["callers"].append(["h2", "CreateNew"])
    assert reason(full, owner, "CreateNew", False) == "competing"
    end["callers"].pop()
    end["hypotheses"] = [[0, 64]]
    assert reason(full, owner, "CreateNew", False) == "shorter-lead"
