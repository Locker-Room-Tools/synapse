"""Contract checks for the research orientation projection."""

import json

import pytest

from research.navigation.fallback59 import encode
from research.navigation.orient62 import compact
from research.navigation.replay62 import unpack


def test_order_and_metadata_survive_round_trip() -> None:
    raw = encode(
        {
            "files": ["app/α.py", "app/empty.py"],
            "matches": [
                {
                    "h": "b",
                    "n": "α",
                    "k": "class",
                    "f": 0,
                    "l": 8,
                    "m": "exact",
                    "t": "α",
                    "ep": True,
                },
                {"h": "a", "n": "α", "k": "class", "f": 0, "l": 3, "m": "exact", "t": "α"},
            ],
            "weak": [
                {
                    "h": "c",
                    "n": "αβ",
                    "k": "class",
                    "f": 0,
                    "l": 10,
                    "m": "prefix",
                    "t": "α",
                    "in": 2,
                },
            ],
            "file_matches": [{"f": 1, "t": "empty.py", "d": 0}],
            "unmatched_terms": ["missing"],
            "crowded_terms": {"α": 100},
            "coverage": {
                "scope": "ranked-orientation",
                "discovered": 9,
                "returned": 3,
                "omitted": 6,
            },
            "payload_complete": False,
            "budget": {"complete": False, "dropped": {"weak": 6}},
        }
    )
    packed = compact(raw)
    data = json.loads(packed)
    assert data["match_fields"] == ["h", "n", "k", "f", "l", "m", "t", "in", "ep"]
    assert data["matches"][0][-2:] == [None, True]
    assert data["matches"][1][-1] == "α"
    assert data["weak"][0][-1] == 2
    assert len(packed.encode()) < len(raw.encode())
    assert encode(unpack(packed)) == raw
    assert compact(packed) == packed


@pytest.mark.parametrize(
    "raw",
    [
        '{"map":{"entrypoints":[]}}',
        '{"matches":[],"file_matches":[{"f":0,"t":"empty.py","d":0}],"files":["empty.py"]}',
        '{"matches":[{"h":"b","n":"run","k":"class","f":0,"l":3,"m":"exact","t":"run","in":1}]}',
        '{"matches":[{"h":"a"},{"h":"b"}]}',
        '{"matches":[{"h":"a","n":"foo","f":0,"l":3,"extra":1},{"h":"b","n":"x","f":1,"l":3}]}',
        '{"matches":[{"h":"a","n":null,"f":0,"l":3},{"h":"b","n":"x","f":1,"l":3}]}',
    ],
)
def test_preserve_small_or_unrecognized_pages(raw: str) -> None:
    assert compact(raw) == raw
