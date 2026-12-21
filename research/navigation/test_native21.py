"""Controls for the Go path replay independent of the installed Go toolchain."""

import json

from research.navigation.go21 import Sites, corpus
from research.navigation.native21 import audit


def test_decoys_exclude_reachable_names_and_closures() -> None:
    def call(owner: int, kind: str, file: str = "") -> dict[str, object]:
        return dict(
            Caller=owner,
            Kind=kind,
            Name="Run",
            Line=1,
            Column=5,
            Target=dict(File=file, Offset=0) if file else None,
        )

    labels = b"\n".join(
        json.dumps(dict(file=f, sites=sites)).encode()
        for f, sites in [
            ("a.go", [call(0, "method", "b.go"), call(0, "interface"), call(-1, "external")]),
            ("b.go", [call(0, "method", "c.go")]),
            ("d.go", [call(0, "method", "e.go")]),
        ]
    )
    _, cases = corpus(labels)
    assert cases == [
        ("positive", (("a.go", 0), ("c.go", 0))),
        ("interface", (("a.go", 0), ("e.go", 0))),
        ("method", (("b.go", 0), ("e.go", 0))),
        ("method", (("d.go", 0), ("b.go", 0))),
        ("method", (("d.go", 0), ("c.go", 0))),
    ]


def test_hops_require_physical_site_even_on_same_line() -> None:
    pair = (("a.go", 0), ("b.go", 10))
    ids = {"src": pair[0], "dst": pair[1]}
    truth: Sites = {pair: {(2, 7)}}
    stored: Sites = {pair: {(2, 7), (2, 19)}}
    hop = dict(file="a.go", line=2, use="invocation", res="scoped")
    reply = dict(nodes=[{"h": "src"}, {"h": "dst"}], hops=[hop])
    assert audit(reply, pair, ids, truth, truth, False) == [True]
    assert audit(reply, pair, ids, truth, stored, False) == [False]
    hop.update(res="backend", column=19)
    assert audit(reply, pair, ids, truth, stored, True) == [False]
    hop.update(column=7)
    assert audit(reply, pair, ids, truth, stored, True) == [True]
