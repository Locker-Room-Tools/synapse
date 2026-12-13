"""Only response-local, unambiguous references can round-trip."""

import pytest

from research.benchmarks.trial import wire
from research.navigation.handles72 import pack, restore
from research.navigation.overlap70 import Row
from synapse.core.index import symbol_handle


def test_repeated_handles_preserve_source_and_shared_arrays() -> None:
    h, other = symbol_handle("one"), symbol_handle("two")
    page: Row = dict(
        group_fields=["h", "n", "f", "l", "sites"],
        symbols=[
            dict(h=h, src=dict(text=h, next=h), siblings=[dict(h=other, n=h, l=3)]),
            dict(
                h=other,
                siblings={"from": 0},
                callers=[[h, "one", 0, 1, []], [None, "?", None, None, []]],
            ),
        ],
        coverage=dict(source_truncated=[h]),
        missing=[h],
    )
    before = wire(page)
    counts = pack(page)
    assert counts["repeats"] == 3
    assert page["handles"] == [h, other]
    assert page["symbols"][1]["callers"][0][0] == 0
    assert page["symbols"][0]["siblings"] == [dict(h=1, n=h, l=3)]
    assert page["symbols"][0]["src"] == dict(text=h, next=h)
    assert page["missing"] == [h]
    restore(page)
    assert wire(page) == before


@pytest.mark.parametrize("ref", [-1, 1, False, "0"])
def test_invalid_local_reference(ref: object) -> None:
    with pytest.raises(ValueError, match="index"):
        restore(dict(handles=[symbol_handle("one")], symbols=[dict(h=ref)], coverage={}))
