"""Bounds and selection controls for the exact-name experiment."""

import json

import pytest

from research.navigation.orient58 import Entry, exact_page, redundant_scope


def test_exact_page_balances_groups_and_counts_escaped_rows() -> None:
    a, b = ("a.cs", "Visit"), ("b.cs", "Accept")
    rows: list[Entry] = [(str(i), i, '"\\λ' * 12) for i in range(100)]
    raw = exact_page({a: rows, b: rows}, (a, b))
    assert len(raw) <= 3200
    first, second = json.loads(raw)["groups"]
    assert first["total"] == second["total"] == 100
    assert 0 < len(second["rows"]) <= len(first["rows"]) < 100
    assert len(first["rows"]) - len(second["rows"]) <= 1
    assert first["rows"][0] == list(rows[0])


def test_name_only_keeps_files_and_explicit_empty_groups() -> None:
    a, b = ("", "Read"), ("", "Write")
    row: Entry = ("h", 1, "Reader", "first.go")
    page = json.loads(exact_page({a: [row]}, (a, b)))
    assert page["fields"][-1] == "file"
    assert page["groups"][0]["rows"] == [list(row)]
    assert page["groups"][1]["total"] == 0
    with pytest.raises(ValueError, match="budget"):
        exact_page({}, (("z" * 3200, "name"),))


def test_skip_scope_only_for_repeated_names_confined_to_one_visible_file() -> None:
    data = {
        "files": ["a.cs", "b.cs"],
        "matches": [{"n": "Visit", "f": 0}, {"n": "Run", "f": 0}, {"n": "Read", "f": 1}],
        "weak": [{"n": "Visit", "f": 0}, {"n": "Run", "f": 1}],
    }
    assert redundant_scope(data) == {("a.cs", "Visit")}
