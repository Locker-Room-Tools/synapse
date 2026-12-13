"""Line coverage and scope controls for inspection after a path miss."""

import json
from types import SimpleNamespace
from unittest.mock import patch

from research.navigation.capture59 import routes
from research.navigation.fallback59 import Reply, encode, evidence, locations, project, score


def example() -> Reply:
    weak = [1, 9, "ambiguous", "low", "invocation"]
    return dict(
        files=["start.py", "next.py", "end.py"],
        group_fields=["h", "n", "f", "l", "sites", "more"],
        site_fields=["f", "l", "res", "conf", "use"],
        symbols=[
            dict(
                h="one",
                f=0,
                src=dict(lines=[1, 2], text="a\nb"),
                hypotheses=[weak],
                hyp_total=5,
                siblings=[dict(h="extra")],
                callees=[[None, "suggestion", None, None, [[0, 2, "unresolved", "low", None]]]],
            ),
            dict(h="two", f=2, src=dict(lines=[5, 6], text="c\nd"), in_omitted=3),
        ],
        coverage=dict(extraction=[]),
        payload_complete=False,
    )


def test_route_cannot_mix_alternate_witnesses_or_file_names() -> None:
    a, b, c, d = (("a", 0), ("b", 0), ("c", 0), ("d", 0))
    graph = {a: {b: {1, 3}, c: {2}}, b: {d: {5}, a: {9}}, c: {d: {4}}}
    paths = [[set(hop) for hop in path] for path in routes(graph, (a, d))]
    assert len(paths) == 2
    hint = dict(first=1, file="a", text="first")
    assert evidence(paths, hint)["first"]
    view: Reply = dict(files=["c", "b"], symbols=[dict(f=0, src=dict(lines=[4, 5]))], hint=hint)
    assert not evidence(paths, view)["route"]
    view["symbols"][0]["f"] = 1
    assert evidence(paths, view)["route"]


def test_balanced_keeps_weak_signals_and_does_not_repeat_source() -> None:
    original = example()
    hint = dict(file="start.py", first=1, line=2, text="a\nb")
    view = project(original, hint, "balanced")
    assert view["status"] == "not-found" and not view["coverage"]["exhaustive"]
    assert "hint" not in view and "siblings" not in view["symbols"][0]
    assert "src" not in view["symbols"][1]
    assert view["symbols"][1]["in_omitted"] == 3
    assert view["symbols"][0]["hypotheses"] == original["symbols"][0]["hypotheses"]
    assert locations(original)[1] == locations(view)[1]
    assert locations(original) == locations(project(original, hint, "sources"))
    assert "hint" in project(original, hint | {"file": "another.py"}, "balanced")
    assert "hint" not in project(original, hint | {"line": 8, "text": "x" * 9600}, "balanced")


def test_measure_against_frozen_route_after_projection() -> None:
    packet = dict(
        project="sample",
        pair=[["start.py", 0], ["end.py", 0]],
        handles=["one", "two"],
        full=encode(example()),
        hint=None,
        routes=[[[["start.py", 2]], [["next.py", 9]]]],
    )
    tokenizer = SimpleNamespace(get_encoding=lambda _: SimpleNamespace(encode_ordinary=str.encode))
    with patch("research.navigation.fallback59.import_module", return_value=tokenizer):
        (row,) = score(iter([json.loads(json.dumps(packet))]))
    assert row["directed"]["route"] == 0 and row["balanced"]["route"] == 1
    assert row["sources"]["source"] == row["full"]["source"] == 1
    assert row["plain"] == row["balanced"]
    assert row["both_plain"] == row["sources"]
    assert "site" not in row
