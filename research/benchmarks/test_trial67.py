import json

from research.benchmarks.trial67 import TRIAL, compare, schema


def test_compact_is_optional_only_in_choice_schema() -> None:
    for arm in ("standard", "choice"):
        page = json.loads(schema(arm))
        assert ("mode=compact" in page["description"]) == (arm == "choice")
        modes = page["inputSchema"]["properties"]["mode"]["enum"]
        assert ("compact" in modes) == (arm == "choice")
    assert TRIAL.arm("a", 2) != TRIAL.arm("a", 5)
    assert "error" in compare(
        {}, "standard", 1, "inspect", ['{"mode":"compact","symbols":["a","b"]}']
    )


def test_guidance_changes_only_description() -> None:
    plain = json.loads(schema("choice"))
    guided = json.loads(schema("guided"))
    assert "exactly two endpoints" in guided.pop("description")
    assert "After a miss, mode=compact on [start,end]" in plain.pop("description")
    assert plain == guided
