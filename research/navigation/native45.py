"""Reconcile memchr trait targets and check a receiver edit through the installed server."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any
from unittest.mock import patch

from research.navigation.cargo09 import capture
from research.navigation.native24 import call
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route
from research.navigation.paths13 import inventory
from research.navigation.rust09 import same, source_tree
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_backend_target
from synapse.core.semantics import CallBatch, Evidence, Location, Snapshot, bind, rust, rust_call
from synapse.core.watch import project_workspace
from synapse.core.workspace import db_path

LIB = """pub trait Mark {
    fn required(&self) -> u8;
    fn provided(&self) -> u8 { 3 }
}
pub struct Red;
pub struct Tan;
impl Mark for Red {
    fn required(&self) -> u8 { 10 }
}
impl Mark for Tan {
    fn required(&self) -> u8 { 20 }
    fn provided(&self) -> u8 { 4 }
}
pub fn generic<T: Mark>(x: &T) -> u8 {
    x.required() + x.provided()
}
pub fn dynamic(x: &dyn Mark) -> u8 {
    x.required() + x.provided()
}
pub fn selected() -> u8 {
    let x = Red;
    x.required() + x.provided()
}
pub fn run() -> [u8; 5] {
    [generic(&Red), generic(&Tan), dynamic(&Red), dynamic(&Tan), selected()]
}
"""
DIGEST = "f4fdc1cf4c6e84706dfb14b300eedf1055d1b49e535f579dbdc2a9988c2a3474"


def trace(root: Path, arm: str) -> dict[int, str]:
    with patch.dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root)):
        host = project_workspace(root)
    assert host
    build, inputs = host._inputs()
    sources = dict(inputs)
    assert not index_workspace(root).failed_files
    snap = Snapshot.capture(
        root, sources, provider="rust-analyzer", version=host._version, build=build, generation=arm
    )
    edges: dict[tuple[str, int], list[Location | None]] = {}

    def record(fact: Evidence, *args: Any, **kwargs: Any) -> Evidence:
        site = fact.site
        edges[site.file, site.start] = [
            target
            for use, target in kwargs["outgoing"]
            if use.file == site.file and use.start <= site.start and site.end <= use.end
        ]
        return rust_call(fact, *args, **kwargs)

    with patch.object(rust, "rust_call", record):
        batch = host._produce(snap, sources, Event())
    assert host._inputs() == (build, inputs)
    calls = CallBatch.collect(snap, batch)
    labels = root.parent / f"{arm}.labels"
    capture(root, labels, False, True)
    data = json.loads(labels.read_bytes())
    assert not data["ambiguous"]
    if arm == "memchr":
        assert (
            sha256(labels.read_bytes()).hexdigest()
            == "21dd4e27db35f2e8444936f115920a3dfceab68e23562cd64bb2e908bddd3491"
        )
        assert len(calls.outgoing) == 358
    symbols = inventory(root, "memchr", sources, symbols_only=True)[0]
    ids = {s["handle"]: s for s in symbols}
    index = SymbolIndex(db_path(root), read_only=True)
    frozen = []
    results: Counter[str] = Counter()
    controls = []
    with index.read_session() as reads:
        for (file, line, col), row in data["calls"]:
            decl = row["target"]
            if not row["caller"] or not decl:
                continue
            raw = sources[file]
            offset = sum(map(len, raw.splitlines(keepends=True)[: line - 1])) + col - 1
            key = file, offset
            if key not in batch:
                continue
            (fact,) = batch[key]
            if fact.role == "call":
                continue
            frozen.append(
                (file, line, col, "candidate" if fact.role == "candidate" else "reference")
            )
            (scip,) = fact.targets
            (lsp,) = edges[key]
            assert lsp
            agree = (scip.file, scip.start, scip.end) == (lsp.file, lsp.start, lsp.end)
            (compiler,) = [s for s in symbols if same(s, decl, sources)]
            target = sources[lsp.file]
            node = source_tree(target).root_node.descendant_for_byte_range(lsp.start, lsp.end)
            assert node and node.parent and node.parent.child_by_field_name("name") == node
            assert target[lsp.start : lsp.end] == decl["name"].encode()
            bound = bind(reads, fact, snap)
            assert not bound.call_site and not fact.owner
            if fact.role == "candidate":
                assert agree and bound.handle in ids and bound.handle != compiler["handle"]
                results["implementation"] += 1
            else:
                assert (
                    lsp.file == compiler["file_path"]
                    and node.parent.end_byte == compiler["end_byte"]
                )
                if agree:
                    assert (
                        fact.role == "declaration"
                        and bound.handle == compiler["handle"]
                        and not bound.gap
                    )
                    results[node.parent.type] += 1
                else:
                    assert fact.role == "reference" and bound.gap
                    results[bound.gap] += 1
            if arm != "memchr":
                controls.append((line, col, fact.role, target.count(b"\n", 0, lsp.start) + 1))
                opened, reply = inspect_backend_target(
                    index, (fact,), workspace_root=root, current=lambda: snap
                )
                assert (
                    opened == bound
                    and reply
                    and json.loads(reply)["symbols"][0]["h"] == bound.handle
                )
    print(arm, dict(results), dict(calls.excluded), controls)
    if arm == "memchr":
        assert sha256(json.dumps(frozen).encode()).hexdigest() == DIGEST
        assert results == {
            "function_signature_item": 200,
            "function_item": 6,
            "implementation": 53,
            "unavailable": 16,
            "unverified-site": 1,
        }
    else:
        expected = [
            (line, col, "declaration", dest) for line in (15, 18) for col, dest in [(7, 2), (22, 3)]
        ]
        assert controls == expected + [
            (22, 7, "candidate", 8 if arm == "Red" else 11),
            (22, 22, "declaration", 3) if arm == "Red" else (22, 22, "candidate", 12),
        ]
    return {s["start_line"]: s["handle"] for s in symbols if s["file_path"] == "src/lib.rs"}


async def installed(python: Path, root: Path, ids: dict[int, str]) -> None:
    generation = ""
    async with session(python, root, root, True) as client:
        for receiver, count in [("Red", 5), ("Tan", 4)]:
            if generation:
                save(root / "src/lib.rs", LIB.replace("let x = Red;", "let x = Tan;"))
            current = await route(client, [ids[24], ids[20]], [25])
            assert current != generation
            generation = current
            for caller in [14, 17, 20]:
                for dest in [2, 3, 8, 11, 12]:
                    page = json.loads(
                        await call(client, None, symbols=[ids[caller], ids[dest]], mode="path")
                    )
                    assert page["status"] == "not-found" and not page.get("hops"), page
                    coverage = page["coverage"]
                    assert coverage["generation"] == generation and not coverage["limits_hit"]
                    excluded = coverage["excluded_sites"]
                    assert excluded["declaration"] == count and excluded["candidate"] == 6 - count
            print(receiver, "15 exclusions")


def run(cache: Path, base: Path) -> None:
    old = cache / "cycle09"
    data = base / "data"
    (data / "bin").mkdir(parents=True)
    shutil.copy(old / "bin/rust-analyzer", data / "bin/rust-analyzer")
    shutil.copytree(old / "batch/node_modules", data / "scip/node_modules")
    os.environ.update(
        SYNAPSE_DATA_DIR=str(data),
        CARGO_NET_OFFLINE="true",
        CARGO_TARGET_DIR=str(base / "target"),
        CARGO_HOME=str(cache / "cycle43/complete"),
    )
    mem = base / "memchr"
    shutil.copytree(old / "crates/memchr-2.8.3", mem)
    trace(mem, "memchr")
    root = base / "fixture"
    (root / "src").mkdir(parents=True)
    (root / "Cargo.toml").write_text('[package]\nname="probe"\nversion="0.1.0"\nedition="2021"\n')
    (root / "src/main.rs").write_text('fn main() { println!("{:?}", probe::run()); }\n')
    lib = root / "src/lib.rs"
    lib.write_text(LIB)
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=root, check=True)
    ids: dict[int, str] = {}
    for arm, value in [("Red", 13), ("Tan", 24)]:
        save(lib, LIB.replace("let x = Red;", f"let x = {arm};"))
        output = subprocess.check_output(
            ["cargo", "run", "--frozen", "--quiet"], cwd=root, text=True
        )
        assert json.loads(output) == [13, 24, 13, 24, value]
        handles = trace(root, arm)
        assert not ids or ids == handles
        ids = handles
    save(lib, LIB)
    assert not index_workspace(root).failed_files
    asyncio.run(installed(cache / "cycle45/venv/bin/python", root, ids))


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp).resolve())
