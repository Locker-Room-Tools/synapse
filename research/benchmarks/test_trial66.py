"""The control must see the unchanged default orientation."""

import json
from unittest.mock import patch

from research.benchmarks.lookup66 import TRIAL


def test_default_and_qualified_alternate_on_identical_tasks() -> None:
    for task in range(1, TRIAL.count + 1):
        assert {TRIAL.arm(s, task) for s in TRIAL.sessions} == {"default", "qualified"}
    case = dict(root=".", orient='{"a":1}', question="why", orient_args=["a"])
    with patch("research.benchmarks.lookup64.qualify", return_value='{"a":2}'):
        for arm, expected in (("default", 1), ("qualified", 2)):
            assert json.loads(TRIAL.reply(case, arm, 1, "show", [])) == dict(
                question="why", args=["a"], evidence=dict(a=expected)
            )


def test_marked_differs_from_compact_only_by_the_separate_line() -> None:
    from research.benchmarks import trial66

    case = dict(full=dict(symbols=[dict(h="a"), dict(h="b")]), root=".", question="?")
    with (
        patch.object(trial66, "SymbolIndex"),
        patch.object(trial66, "inspect_symbols", return_value='{"symbols":[]}') as inspect,
        patch.object(trial66, "classify", return_value=("supported", ("a.cs", 21))),
        patch.object(trial66, "hint", return_value=dict(src="21|call()")),
    ):
        marked = json.loads(trial66.compare(case, "marked", 1, "show", []))
        assert marked["evidence"].pop("candidate") == dict(src="21|call()")
        assert marked == json.loads(trial66.compare(case, "compact", 1, "show", []))
        assert inspect.call_args.args[1].mode == "compact"
