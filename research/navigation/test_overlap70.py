"""Check lossless source references and the boundaries of visible evidence."""

import pytest

from research.benchmarks.trial import wire
from research.navigation.overlap70 import Row, pack, unpack


def window(f: int, first: int, text: str) -> Row:
    return dict(f=f, src=dict(lines=[first, first + text.count("\n")], text=text))


def test_covering_parent_after_child_preserves_every_other_field() -> None:
    child = window(0, 3, "print('🦀')\n")
    parent = window(0, 2, "def foo():\nprint('🦀')\n\nend")
    parent["src"].update(truncated=True, next="cursor")
    child["callees"] = [["h", "name", 0, 4, [[0, 3]]]]
    page = dict(symbols=[child, parent, window(0, 3, "print('🦀')\n")], coverage={"x": 1})
    original = wire(page)
    costs = pack(page)
    assert costs["refs"] == 2 and costs["equal"] == 1 and costs["contained"] == 2
    assert child["src"]["text"] == {"from": 1}
    unpack(page)
    assert wire(page) == original


def test_partial_different_file_missing_or_inconsistent_source_stays_inline() -> None:
    page = dict(
        symbols=[
            window(0, 2, "first line here\nsecond line here"),
            window(0, 3, "second line here\nthird line here"),
            window(1, 2, "first line here"),
            window(0, 2, "different text"),
            dict(f=0, src={"status": "stale"}),
            dict(f=0, src={"lines": [2, 9], "text": "first line here"}),
        ]
    )
    original = wire(page)
    counts = pack(page)
    assert counts["partial"] == 1 and not counts["refs"]
    assert wire(page) == original


def test_equal_spans_use_first_owner_and_reject_broken_references() -> None:
    page = dict(symbols=[window(0, 1, "identical source") for _ in range(3)])
    assert pack(page)["refs"] == 2
    assert page["symbols"][2]["src"]["text"] == {"from": 0}
    page["symbols"][0]["f"] = 1
    with pytest.raises(ValueError, match="Invalid source"):
        unpack(page)
    page["symbols"].pop(0)
    with pytest.raises(ValueError, match="Missing source"):
        unpack(page)


def test_sibling_arrays_preserve_order_file_and_separate_omissions() -> None:
    from research.navigation.overlap70 import restore_siblings, share_siblings

    rows = [{"h": "h1", "n": "one", "l": 1}, {"h": "h2", "n": "two", "l": 2}]
    page = dict(
        symbols=[
            dict(f=0, siblings=rows),
            dict(f=1, siblings=rows),
            dict(f=0, siblings=rows[::-1]),
            dict(f=0, siblings=rows, siblings_omitted=3),
        ]
    )
    original = wire(page)
    assert share_siblings(page) == 1
    assert page["symbols"][3]["siblings"] == {"from": 0}
    restore_siblings(page)
    assert wire(page) == original
    share_siblings(page)
    page["symbols"][3]["f"] = 1
    with pytest.raises(ValueError, match="Invalid sibling list"):
        restore_siblings(page)
