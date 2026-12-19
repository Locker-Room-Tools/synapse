"""Local trust boundaries for the offline native backend experiment."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from research.navigation.evidence09 import bind, snapshot
from research.navigation.rust09 import classify, owner, proposals
from synapse.core.index import hash_source
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path


def test_binding(tmp_path: Path) -> None:
    sources = {"a": "🌍 Run".encode(), "b": b"Run", "dep": b"x"}
    site = dict(file="a", start=5, end=8, name="Run")
    target = dict(file="b", start=0, end=3, name="Run")
    fact = dict(role="candidate", site=site, targets=[target])
    gen = snapshot(tmp_path, "compiler", "features", sources)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE files (path,content_hash)")
        db.executemany(
            "INSERT INTO files VALUES (?,?)", [(k, hash_source(v)) for k, v in sources.items()]
        )
        db.execute("CREATE TABLE symbols (file_path,name,start_byte,end_byte,handle)")
        db.execute("INSERT INTO symbols VALUES ('b','Run',0,3,'one')")
        assert bind(db, sources, gen, gen, fact) == ("candidate", "one")
        for changed in (
            snapshot(tmp_path, "compiler", "other", sources),
            snapshot(tmp_path, "compiler2", "features", sources),
            snapshot(tmp_path, "compiler", "features", sources | {"dep": b"y"}),
            snapshot(
                tmp_path, "compiler", "features", {"renamed": b"x", "a": sources["a"], "b": b"Run"}
            ),
        ):
            assert bind(db, sources, changed, gen, fact) == ("stale", None)
        assert bind(db, sources, gen, gen, fact | {"site": site | {"start": 3}})[0] == "invalid"
        assert bind(db, sources, gen, gen, fact | {"targets": []})[0] == "unavailable"
        assert bind(db, sources, gen, gen, fact | {"targets": [target, target]})[0] == "ambiguous"
        db.execute("INSERT INTO symbols VALUES ('b','Run',0,3,'two')")
        assert bind(db, sources, gen, gen, fact) == ("ambiguous", None)
        db.execute("UPDATE files SET content_hash='old' WHERE path='b'")
        assert bind(db, sources, gen, gen, fact) == ("stale", None)


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("f()", "function_item"),
        ("|| f()", "closure_expression"),
        ("const X: i32 = f()", "const_item"),
        ("static X: i32 = f()", "static_item"),
        ("async { f() }", "async_block"),
    ],
)
def test_owner(expr: str, expected: str) -> None:
    raw = f"fn main() {{ {expr}; }}".encode()
    assert owner(raw, 1, raw.index(b"f()") + 1) == expected


def test_wrong_cfg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "crate"
    (root / "src").mkdir(parents=True)
    file = "src/lib.rs"
    data = b"#[cfg(miri)]\nfn f() {}\n#[cfg(not(miri))]\nfn f() {}\nfn g() { f(); }\n"
    (root / file).write_bytes(data)
    assert not index_workspace(root).failed_files
    site = file, 5, 10
    targets = tmp_path / "demo.targets"
    targets.write_text(json.dumps([[site, [["f", [[file, 2, 4]]]]]]))
    facts = proposals(root, targets, {site})

    def decl(name: str) -> dict[str, object]:
        start = data.rindex(f"fn {name}".encode())
        return dict(
            path=file, offset=start, end=data.index(b"\n", start), name=name, kind="function"
        )

    call = dict(caller=decl("g"), target=decl("f"))
    labels = tmp_path / "labels.json"
    labels.write_text(json.dumps(dict(declarations=list(call.values()), calls=[[site, call]])))
    (result,) = classify(root, facts, labels)
    assert result["status"] == "target-conflict" and not result["target"]
    with closing(sqlite3.connect(db_path(root))) as db:
        assert db.execute("SELECT COUNT(*) FROM symbols WHERE name='f'").fetchone() == (2,)
