"""Validate the offline projection across the main and weak row boundary."""

import json

import pytest

from research.navigation.qualifiers75 import project
from synapse.core.navigation.budget import serialize


def test_repeated_names_round_trip_without_aliasing_distinct_owners() -> None:
    raw = serialize(
        dict(
            match_fields=["h", "q"],
            matches=[["a", "A.f"], ["b"], ["c", "B.f"]],
            weak=[["d", "A.f"], ["e", "B.f"]],
            budget={"estimated_tokens": 0},
        )
    )
    shared = project(raw)
    assert json.loads(shared)["weak"] == [["d", 0], ["e", 2]]
    assert project(project(shared, restore=True)) == shared


@pytest.mark.parametrize("target", [False, -1, 1, 2, 3, 4])
def test_reject_invalid_qualifier_references(target: object) -> None:
    raw = serialize(
        dict(match_fields=["h", "q"], matches=[["a", "A.f"], ["b"], ["c", 0], ["d", target]])
    )
    with pytest.raises(ValueError, match="direct reference"):
        project(raw, restore=True)
