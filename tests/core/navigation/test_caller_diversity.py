"""Preserve both test and implementation callers at equal evidence strength."""

from pathlib import Path
from typing import Any

import pytest

from synapse.core.index import symbol_handle
from synapse.core.models import Confidence, ResolutionMethod
from synapse.core.navigation import InspectRequest, inspect_symbols

from .builders import add_file, build_index, decode_inspection, make_reference, make_symbol


def _inspect(
    tmp_path: Path,
    *,
    count: int = 12,
    caller_prefix: str = "caller_",
    first: str = "tests/test_first.py",
    other: str = "src/other.py",
    resolution: ResolutionMethod = ResolutionMethod.EXACT,
    confidence: Confidence = Confidence.HIGH,
    usage: str = "invocation",
    budget: int = 2400,
) -> dict[str, Any]:
    index = build_index(tmp_path)
    add_file(index, "target.py", [make_symbol("target", "target", "target.py")])
    callers = [make_symbol(f"c{i}", f"{caller_prefix}{i}", first, line=i + 1) for i in range(count)]
    add_file(
        index,
        first,
        callers,
        [
            make_reference(
                f"r{i}",
                from_symbol_id=c.id,
                to_symbol_id="target",
                from_file_path=first,
                line=c.start_line,
            )
            for i, c in enumerate(callers)
        ],
    )
    add_file(
        index,
        other,
        [make_symbol("other", "other", other, line=100)],
        [
            make_reference(
                "last",
                from_symbol_id="other",
                to_symbol_id="target",
                from_file_path=other,
                line=100,
                resolution=resolution,
                confidence=confidence,
                usage_kind=usage,
            )
        ],
    )
    result = decode_inspection(
        inspect_symbols(
            index,
            InspectRequest(symbols=(symbol_handle("target"),), token_budget=budget),
            workspace_root=tmp_path,
        )
    )
    assert result["budget"]["estimated_tokens"] <= budget
    entry: dict[str, Any] = result["symbols"][0]
    return entry


@pytest.mark.parametrize(
    "first,other",
    [
        ("tests/test_first.py", "src/other.py"),
        ("src/first.py", "app.Tests/other.py"),
    ],
)
def test_mixed_callers_at_direction_cap(tmp_path: Path, first: str, other: str) -> None:
    result = _inspect(tmp_path, first=first, other=other)
    assert [g["n"] for g in result["callers"]] == [*(f"caller_{i}" for i in range(11)), "other"]
    assert result["in_total"] == 13
    assert result["in_omitted"] == 1


def test_mixed_callers_survive_budget_trimming(tmp_path: Path) -> None:
    caller_prefix = "caller_handling_the_shared_workflow_for_the_selected_target_"
    result = _inspect(tmp_path, count=11, caller_prefix=caller_prefix, budget=500)
    names = [g["n"] for g in result["callers"]]
    assert 2 <= len(names) < 12
    assert names[0] == f"{caller_prefix}0"
    assert names[-1] == "other"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"resolution": ResolutionMethod.UNIQUE_NAME},
        {"confidence": Confidence.MEDIUM},
        {"usage": "base-type"},
        {"other": "tests/test_other.py"},
    ],
)
def test_no_promotion_outside_a_tied_caller_pair(tmp_path: Path, kwargs: dict[str, Any]) -> None:
    result = _inspect(tmp_path, **kwargs)
    assert [g["n"] for g in result["callers"]] == [f"caller_{i}" for i in range(12)]


def test_no_reordering_when_all_callers_fit(tmp_path: Path) -> None:
    result = _inspect(tmp_path, count=3)
    assert [g["n"] for g in result["callers"]] == ["caller_0", "caller_1", "caller_2", "other"]
