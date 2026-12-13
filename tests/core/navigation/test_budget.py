"""Tests for deterministic budget estimation and enforcement."""

from collections.abc import Callable

import pytest

from synapse.core.navigation import budget
from synapse.core.navigation.budget import (
    CHARS_PER_TOKEN,
    INSPECT_DEFAULT_TOKEN_BUDGET,
    INSPECT_MIN_TOKEN_BUDGET,
    ORIENT_DEFAULT_TOKEN_BUDGET,
    ORIENT_MAX_TOKEN_BUDGET,
    ORIENT_MIN_TOKEN_BUDGET,
    PUBLIC_MAX_TOKEN_BUDGET,
    DropStep,
    clamp,
    enforce_budget,
    estimate_tokens,
    serialize,
)


def test_estimate_tokens_is_conservative_ceiling() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("abc") == 1
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("abcde") == 2


def test_clamp_bounds() -> None:
    assert clamp(1, ORIENT_MIN_TOKEN_BUDGET, ORIENT_MAX_TOKEN_BUDGET) == ORIENT_MIN_TOKEN_BUDGET
    assert clamp(10**9, ORIENT_MIN_TOKEN_BUDGET, ORIENT_MAX_TOKEN_BUDGET) == ORIENT_MAX_TOKEN_BUDGET
    assert clamp(800, ORIENT_MIN_TOKEN_BUDGET, ORIENT_MAX_TOKEN_BUDGET) == 800


def test_navigation_budget_constants() -> None:
    """The two tools' default budgets and the public ceiling are core constants."""
    assert ORIENT_DEFAULT_TOKEN_BUDGET == 800
    assert ORIENT_MIN_TOKEN_BUDGET == 400
    assert ORIENT_MAX_TOKEN_BUDGET == 1200
    assert INSPECT_DEFAULT_TOKEN_BUDGET == 2400
    assert INSPECT_MIN_TOKEN_BUDGET <= INSPECT_DEFAULT_TOKEN_BUDGET <= PUBLIC_MAX_TOKEN_BUDGET
    assert PUBLIC_MAX_TOKEN_BUDGET == 4000


def test_serialize_is_compact_and_ordered() -> None:
    assert serialize({"b": 1, "a": [1, 2]}) == '{"b":1,"a":[1,2]}'


def _make_state_and_steps(item_count: int) -> tuple[list[str], list[DropStep]]:
    items = [f"item-{i:03d}-{'x' * 40}" for i in range(item_count)]

    def drop_last() -> bool:
        if items:
            items.pop()
            return True
        return False

    steps = [DropStep(category="items", apply=drop_last) for _ in range(item_count)]
    return items, steps


def test_enforce_budget_returns_untruncated_payload_when_it_fits() -> None:
    items, steps = _make_state_and_steps(3)

    def assemble(truncation: dict[str, object]) -> dict[str, object]:
        return {"items": list(items), "truncation": truncation}

    def minimal(truncation: dict[str, object]) -> dict[str, object]:
        return {"truncation": truncation}

    text = enforce_budget(assemble, steps, minimal, token_budget=ORIENT_MIN_TOKEN_BUDGET)
    assert len(items) == 3
    assert '"complete":true' in text
    assert '"dropped"' not in text


def test_enforce_budget_drops_items_until_the_hard_cap_holds() -> None:
    items, steps = _make_state_and_steps(200)

    def assemble(truncation: dict[str, object]) -> dict[str, object]:
        return {"items": list(items), "truncation": truncation}

    def minimal(truncation: dict[str, object]) -> dict[str, object]:
        return {"truncation": truncation}

    text = enforce_budget(assemble, steps, minimal, token_budget=ORIENT_MIN_TOKEN_BUDGET)
    assert len(text) <= ORIENT_MIN_TOKEN_BUDGET * CHARS_PER_TOKEN
    assert 0 < len(items) < 200
    assert '"complete":false' in text
    assert '"dropped":{"items":' in text
    assert estimate_tokens(text) <= ORIENT_MIN_TOKEN_BUDGET


@pytest.mark.parametrize(("over_cap", "initial_passes"), [(1, 1), (0, 2)])
def test_enforce_budget_checks_fresh_candidates_at_the_character_cap(
    monkeypatch: pytest.MonkeyPatch, over_cap: int, initial_passes: int
) -> None:
    token_budget = ORIENT_MIN_TOKEN_BUDGET
    char_budget = token_budget * CHARS_PER_TOKEN
    initial_meta: dict[str, object] = {
        "budget_tokens": token_budget,
        "estimated_tokens": 0,
        "complete": True,
    }
    items, steps = _make_state_and_steps(1)

    def assemble(meta: dict[str, object]) -> dict[str, object]:
        return {"items": list(items), "truncation": meta}

    space = char_budget - len(serialize(assemble(initial_meta))) + len(items[0])
    items[0] = "é" * (space + over_cap)
    serializations: list[str] = []

    def record(payload: dict[str, object]) -> str:
        text = serialize(payload)
        serializations.append(text)
        return text

    monkeypatch.setattr(budget, "serialize", record)
    result = enforce_budget(assemble, steps, assemble, token_budget=token_budget)

    dropped_meta: dict[str, object] = {**initial_meta, "complete": False, "dropped": {"items": 1}}
    expected = assemble(dropped_meta)
    dropped_meta["estimated_tokens"] = estimate_tokens(serialize(expected))
    assert result == serialize(expected)
    assert len(serializations[0]) == char_budget + over_cap
    assert len(serializations) == initial_passes + 2


def test_enforce_budget_falls_back_to_minimal_envelope_with_shrink_key() -> None:
    payload_filler = "y" * (ORIENT_MIN_TOKEN_BUDGET * CHARS_PER_TOKEN * 2)

    def assemble(truncation: dict[str, object]) -> dict[str, object]:
        return {"filler": payload_filler, "truncation": truncation}

    def minimal(truncation: dict[str, object]) -> dict[str, object]:
        return {"symbols": ["symbol-1"], "truncation": truncation}

    text = enforce_budget(
        assemble, [], minimal, token_budget=ORIENT_MIN_TOKEN_BUDGET, shrink_key="symbols"
    )
    assert len(text) <= ORIENT_MIN_TOKEN_BUDGET * CHARS_PER_TOKEN
    assert '"symbols":["symbol-1"]' in text
    assert '"reason":"hard-cap"' in text


def test_minimal_envelope_shrinks_configured_key_until_it_fits() -> None:
    """The shrink key drives the last-resort entry trimming, not a hard-coded name."""
    wide_entries = [f"entry-{i:02d}-{'w' * 60}" for i in range(40)]

    def assemble(truncation: dict[str, object]) -> dict[str, object]:
        return {"filler": "f" * 10**5, "truncation": truncation}

    def minimal(truncation: dict[str, object]) -> dict[str, object]:
        return {"symbols": list(wide_entries), "truncation": truncation}

    text = enforce_budget(
        assemble, [], minimal, token_budget=ORIENT_MIN_TOKEN_BUDGET, shrink_key="symbols"
    )
    assert len(text) <= ORIENT_MIN_TOKEN_BUDGET * CHARS_PER_TOKEN
    assert '"symbols":[' in text


def test_enforce_budget_is_deterministic() -> None:
    first_items, first_steps = _make_state_and_steps(50)
    second_items, second_steps = _make_state_and_steps(50)

    def make_assemble(
        items: list[str],
    ) -> Callable[[dict[str, object]], dict[str, object]]:
        def assemble(truncation: dict[str, object]) -> dict[str, object]:
            return {"items": list(items), "truncation": truncation}

        return assemble

    def minimal(truncation: dict[str, object]) -> dict[str, object]:
        return {"truncation": truncation}

    first = enforce_budget(
        make_assemble(first_items), first_steps, minimal, token_budget=ORIENT_MIN_TOKEN_BUDGET
    )
    second = enforce_budget(
        make_assemble(second_items), second_steps, minimal, token_budget=ORIENT_MIN_TOKEN_BUDGET
    )
    assert first == second


def test_truncation_only_envelope_never_looks_complete() -> None:
    """When even the minimal envelope cannot fit, the fallback admits incompleteness."""
    filler = "z" * (ORIENT_MIN_TOKEN_BUDGET * CHARS_PER_TOKEN * 3)

    def assemble(truncation: dict[str, object]) -> dict[str, object]:
        return {"filler": filler, "truncation": truncation}

    def minimal(truncation: dict[str, object]) -> dict[str, object]:
        return {"filler": filler, "matches": [], "truncation": truncation}

    text = enforce_budget(assemble, [], minimal, token_budget=ORIENT_MIN_TOKEN_BUDGET)
    assert len(text) <= ORIENT_MIN_TOKEN_BUDGET * CHARS_PER_TOKEN
    assert '"complete":false' in text
    assert '"reason":"hard-cap"' in text


def test_bounded_drops_skip_only_impossible_candidates() -> None:
    def run(*, bounded: bool) -> tuple[str, int]:
        items, steps = _make_state_and_steps(50)
        passes = 0

        def assemble(meta: dict[str, object]) -> dict[str, object]:
            nonlocal passes
            passes += 1
            return {"items": list(items), "budget": meta}

        def bound(_payload: dict[str, object]) -> int:
            return len(serialize({"item": items[-1]}))

        if bounded:
            steps = [DropStep(step.category, step.apply, bound) for step in steps]
        return enforce_budget(assemble, steps, assemble, token_budget=400), passes

    reference, slow = run(bounded=False)
    actual, fast = run(bounded=True)
    assert actual == reference
    assert fast < slow
