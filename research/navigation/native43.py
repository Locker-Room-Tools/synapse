"""Trace the fixed matchit library sites with three offline Cargo homes."""

import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any
from unittest.mock import patch

from research.navigation.cargo09 import capture
from research.navigation.native34 import labels, validate
from research.navigation.paths13 import inventory
from research.navigation.rust09 import same
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.semantics import CallBatch, Snapshot, bind, load_rust_scip, rust, rust_location
from synapse.core.semantics.rust_lsp import Report, hierarchy
from synapse.core.watch import project_workspace
from synapse.core.workspace import db_path

type Site = tuple[str, int]
type Calls = dict[Site, tuple[str, str]]
MISSING = {(57, 35), (163, 52), (206, 35), (234, 55), (246, 55), (260, 72)}


def expected(root: Path, sources: dict[str, bytes]) -> Calls:
    path = root.parent / "default.labels"
    capture(root, path, False, True)
    assert (
        sha256(path.read_bytes()).hexdigest()
        == "4a17369ac513b138c987e32483e5c7159bf9fac8f23bc23d6c4ade92d4960419"
    )
    symbols, refs, _ = inventory(root, "matchit", sources)
    data = json.loads(path.read_bytes())
    anchors = {}
    for decl in data["declarations"]:
        file = decl["path"]
        line = sources[file].count(b"\n", 0, decl["offset"]) + 1
        anchors[f"{file}:{line}:{decl['name']}"] = decl
    local = {tuple(site): row for site, row in data["calls"] if row["target"]}
    named = {key for key, row in local.items() if row["caller"]}
    assert (len(local), len(named)) == (88, 82)
    calls: Calls = {}
    for case in labels():
        if case.language != "rust" or case.sites == "-":
            continue
        validate(root, case)
        (caller,) = [s for s in symbols if same(s, anchors[case.caller], sources)]
        (target,) = [s for s in symbols if same(s, anchors[case.target], sources)]
        file = case.file(case.caller)
        for site in case.sites.split():
            line, col = map(int, site.split(":"))
            named.remove((file, line, col))
            row = local[file, line, col]
            assert row["caller"] == anchors[case.caller] and row["target"] == anchors[case.target]
            offset = rust_location(file, sources[file], [line - 1, col - 1, col - 1]).start
            key = file, offset
            assert refs[key]["handle"] == caller["handle"]
            calls[key] = caller["handle"], target["handle"]
    assert not named and len(calls) == 82 and len(set(calls.values())) == 46
    return calls


def trace(root: Path, home: Path, ready: bool) -> Calls:
    os.environ["CARGO_HOME"] = str(home)
    host = project_workspace(root)
    assert host
    build, inputs = host._inputs()
    target = json.loads(build)["cargo"]["target"]
    sysroot = subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip()
    meta = subprocess.run(
        [
            "cargo",
            "metadata",
            "--format-version",
            "1",
            "--frozen",
            "--filter-platform",
            target,
            "--manifest-path",
            f"{sysroot}/lib/rustlib/src/rust/library/Cargo.toml",
        ],
        env=dict(os.environ, RUSTC_BOOTSTRAP="1"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    if ready:
        assert meta.returncode == 0, meta.stderr
    else:
        assert meta.returncode and b"no matching package named `moto-rt`" in meta.stderr, (
            meta.stderr
        )
    with patch.dict(os.environ, CARGO_BUILD_TARGET=target):
        wanted = expected(root, dict(inputs))
    snap = Snapshot.capture(
        root,
        inputs,
        provider="rust-analyzer",
        version=host._version,
        build=build,
        generation=home.name,
    )
    reports: dict[str, Report] = {}
    sites: rust.Sites = {}
    select = rust._await_sites

    async def selected(*args: Any) -> rust.Sites:
        sites.update(await select(*args))
        return sites

    async def record(*args: Any) -> dict[str, Report]:
        reports.update(await hierarchy(*args))
        return reports

    with (
        patch.object(rust, "_await_sites", selected),
        patch.object(rust, "hierarchy", record),
        patch.object(rust, "load_rust_scip", wraps=load_rust_scip) as load,
    ):
        batch = host._produce(snap, inputs, Event())
    assert isinstance(batch, dict)
    assert host._inputs() == (build, inputs)
    raw = json.loads(load.call_args.args[0])
    positions = {
        (d["relativePath"], *o["range"][:2])
        for d in raw["documents"]
        for o in d.get("occurrences", [])
        if not o.get("symbolRoles", 0) & 1
    }
    file = "src/tree.rs"
    groups, _ = reports[file]
    gaps = set()
    for line, col in sorted(MISSING):
        start = rust_location(file, inputs[file], [line - 1, col - 1, col - 1]).start
        gaps.add((file, start))
        _, edges = groups[sites[file][start]]
        assert ((file, line - 1, col - 1) in positions) == ready
        assert any(use.start <= start < use.end for use, _ in edges) == ready
        assert [f.role for f in batch[file, start]] == (["call"] if ready else [])
    bound: Calls = {}
    stale = replace(snap, generation="other")
    with SymbolIndex(db_path(root), read_only=True).read_session() as reads:
        for _, fact in CallBatch.collect(snap, batch).outgoing:
            result = bind(reads, fact, snap)
            assert result.call_site and result.owner_handle and result.handle
            assert bind(reads, fact, stale).gap == "stale"
            bound[fact.site.file, fact.site.start] = result.owner_handle, result.handle
    library = {key: pair for key, pair in bound.items() if key[0].startswith("src/")}
    assert gaps <= wanted.keys()
    assert library == {key: pair for key, pair in wanted.items() if ready or key not in gaps}
    assert set(library.values()) == set(wanted.values())
    print(home.name, len(bound), len(library), len(set(library.values())))
    return bound


def run(cache: Path, base: Path) -> None:
    old, current = cache / "cycle09", cache / "cycle43"
    root, data = base / "rust", base / "data"
    shutil.copytree(old / "crates/matchit-0.8.4", root)
    (data / "bin").mkdir(parents=True)
    shutil.copy(old / "bin/rust-analyzer", data / "bin/rust-analyzer")
    shutil.copytree(old / "batch/node_modules", data / "scip/node_modules")
    os.environ.update(
        SYNAPSE_DATA_DIR=str(data),
        SYNAPSE_TRUSTED_WORKSPACE=str(root),
        CARGO_NET_OFFLINE="true",
        CARGO_TARGET_DIR=str(base / "target"),
    )
    assert not index_workspace(root).failed_files
    original = trace(root, old / "cargo", False)
    minus = trace(root, current / "minus", False)
    assert minus == original
    complete = trace(root, current / "complete", True)
    removed = Counter(key[0] for key in original.keys() - complete.keys())
    assert removed == {"tests/insert.rs": 16, "tests/match.rs": 37, "tests/remove.rs": 8}
    assert all(original[key] == complete[key] for key in original.keys() & complete.keys())
    added = Counter(key[0] for key in complete.keys() - original.keys())
    assert added == {"src/tree.rs": 6, "examples/hyper.rs": 1, "tests/match.rs": 1}
    print("added", dict(added), "removed", dict(removed))


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp).resolve())
