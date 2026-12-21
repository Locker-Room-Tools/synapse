"""An existing trusted path cannot override a rejected call in an isolated replay."""

from dataclasses import replace
from pathlib import Path

import pytest

from research.navigation.native10 import inputs
from research.navigation.paths13 import decisions, inventory, replay
from synapse.core.indexing import index_workspace
from synapse.core.semantics import Evidence, Location, Snapshot


def test_no_structural_bypass(tmp_path: Path) -> None:
    root = tmp_path / "crate"
    (root / "src").mkdir(parents=True)
    file = "src/lib.rs"
    raw = b"fn run() { foo(); }\nfn foo() { bar(); }\nfn bar() {}\nfn other() {}\n"
    (root / file).write_bytes(raw)
    assert not index_workspace(root).failed_files
    sources = inputs(root)
    snap = Snapshot.capture(
        root, sources, provider="rust-analyzer", version="fixture", build="host", generation="1"
    )
    symbols, sites, _ = inventory(root, "matchit", sources)
    handles = {row["name"]: row["handle"] for row in symbols}
    pairs = [(handles["run"], handles["bar"])]
    original = replay(root, pairs, None)
    assert len(original[0]) == 2

    def loc(token: bytes, *, definition: bool = False) -> Location:
        start = raw.index(b"fn " + token) + 3 if definition else raw.index(token)
        return Location(file, start, start + len(token), ())

    def call(owner: bytes, target: bytes) -> Evidence:
        return Evidence(
            snap,
            loc(target),
            "call",
            target.decode(),
            (loc(target, definition=True),),
            loc(owner, definition=True),
        )

    first, second = call(b"run", b"foo"), call(b"foo", b"bar")
    a, b = (file, first.site.start), (file, second.site.start)
    accepted = decisions(root, snap, sites, {a: (first,), b: (second,)})
    assert replay(root, pairs, accepted) == original
    for facts in (
        (),
        (second, second),
        (replace(second, role="inactive", targets=(), owner=None),),
        (replace(second, role="candidate", owner=None),),
        (replace(second, role="reference", owner=None),),
        (replace(second, targets=(loc(b"other", definition=True),)),),
        (replace(second, targets=()),),
    ):
        edges = decisions(root, snap, sites, {a: (first,), b: facts})
        assert list(edges.values()) == [handles["foo"]]
        assert replay(root, pairs, edges) == [[]]
    old = replace(second, snapshot=replace(snap, generation="0"))
    for bad in ({a: (first,), b: (old,)}, {a: (second,)}):
        with pytest.raises(ValueError, match="Mixed generation"):
            decisions(root, snap, sites, bad)
    assert replay(root, pairs, None) == original
