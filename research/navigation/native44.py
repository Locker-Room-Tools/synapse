"""Replay the cycle 13 host labels and installed paths across offline Rust toolchains."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from research.navigation.cargo09 import capture
from research.navigation.native34 import Case, labels, paths
from research.navigation.native43 import MISSING
from research.navigation.paths13 import MEM, decisions, inventory, questions, replay, score
from research.navigation.rust09 import same
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.semantics import CallBatch, Snapshot, bind
from synapse.core.watch import project_workspace
from synapse.core.workspace import db_path

type Site = tuple[str, int, int]
type Hits = dict[Site, tuple[str, str]]
HOST = "aarch64-apple-darwin"


def check(base: Path) -> str:
    sysroot = subprocess.check_output(["rustc", "--print", "sysroot"], cwd=base, text=True).strip()
    assert Path(sysroot) == base / "toolchain"
    manifest = Path(sysroot) / "lib/rustlib/src/rust/library/Cargo.toml"
    if not manifest.is_file():
        return "missing sources"
    result = subprocess.run(
        [
            "cargo",
            "metadata",
            "--format-version=1",
            "--frozen",
            "--filter-platform",
            HOST,
            "--manifest-path",
            str(manifest),
        ],
        cwd=base,
        env=dict(os.environ, RUSTC_BOOTSTRAP="1"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=30,
    )
    if result.returncode:
        assert b"moto-rt" in result.stderr, result.stderr
        return "incomplete metadata"
    return "ready"


async def compare(cache: Path, root: Path, arm: str) -> Hits:
    crate = root.name
    with patch.dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root)):
        host = project_workspace(root)
    assert host
    build, inputs = host._inputs()
    assert json.loads(build)["cargo"]["target"] == HOST
    sources = dict(inputs)
    snap = Snapshot.capture(
        root, sources, provider="rust-analyzer", version=host._version, build=build, generation=arm
    )
    batch = await asyncio.to_thread(host._produce, snap, sources, Event())
    assert isinstance(batch, dict)
    assert host._inputs() == (build, inputs)
    symbols, sites, _ = inventory(root, crate, sources)
    pairs = questions(cache / "cycle09/routes.jsonl", crate, symbols)
    routes = replay(root, pairs, decisions(root, snap, sites, batch))
    path = root.parent / f"{crate}.labels"
    capture(root, path, False, True)
    assert path.read_bytes() == (cache / "cycle13" / f"{crate}.default.labels").read_bytes()
    result = score(path, symbols, sources, routes)
    assert result["verified"] == len(pairs) and not result["unsupported"]
    data = json.loads(path.read_bytes())
    assert not data["ambiguous"]
    named = {tuple(k): v for k, v in data["calls"] if v["caller"] and v["target"]}
    ids = {s["handle"]: s for s in symbols}
    calls = CallBatch.collect(snap, batch)
    hits: Hits = {}
    outside: Counter[str] = Counter()
    with SymbolIndex(db_path(root), read_only=True).read_session() as reads:
        for _, fact in calls.outgoing:
            bound = bind(reads, fact, snap)
            assert bound.call_site and bound.owner_handle and bound.handle
            file, offset = fact.site.file, fact.site.start
            raw = sources[file]
            key = file, raw.count(b"\n", 0, offset) + 1, offset - raw.rfind(b"\n", 0, offset)
            if not file.startswith("src/"):
                outside[file.split("/")[0]] += 1
                continue
            if key == ("src/arch/aarch64/neon/packedpair.rs", 73, 56):
                # The compiler labels Finder at column 34, the export labels new at 56.
                other = named[file, 73, 34]
                assert same(ids[bound.owner_handle], other["caller"], sources)
                assert same(ids[bound.handle], other["target"], sources)
                outside["different column"] += 1
                continue
            ref = named[key]
            assert same(ids[bound.owner_handle], ref["caller"], sources)
            assert same(ids[bound.handle], ref["target"], sources)
            hits[key] = bound.owner_handle, bound.handle
    if crate == "memchr":
        assert len(named) == 671 and sum(k[0] in MEM for k in hits) == 96
        assert outside == {"different column": 1}
    else:
        assert len(named) == 82
    print(
        arm, crate, result, len(hits), len(set(hits.values())), dict(outside), dict(calls.excluded)
    )
    return hits


def prepare(cache: Path, base: Path) -> Path:
    old, current = cache / "cycle09", cache / "cycle43"
    data = base / "data"
    (data / "bin").mkdir(parents=True)
    shutil.copy(old / "bin/rust-analyzer", data / "bin/rust-analyzer")
    shutil.copytree(old / "batch/node_modules", data / "scip/node_modules")
    original = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip())
    tools = base / "toolchain"
    (tools / "bin").mkdir(parents=True)
    for binary in ("rustc", "cargo"):
        shutil.copy(original / "bin" / binary, tools / "bin")
    shutil.copytree(original / "lib/rustlib" / HOST, tools / "lib/rustlib" / HOST)
    (driver,) = (original / "lib").glob("librustc_driver*.dylib")
    shutil.copy(driver, tools / "lib")
    node = shutil.which("node")
    assert node
    os.environ.update(
        PATH=f"{tools}/bin:{Path(node).parent}:/usr/bin:/bin:/usr/sbin:/sbin",
        DYLD_LIBRARY_PATH=str(tools / "lib"),
        RUSTUP_HOME=str(base / "empty"),
        SYNAPSE_DATA_DIR=str(data),
        CARGO_NET_OFFLINE="true",
        CARGO_TARGET_DIR=str(base / "target"),
        CARGO_HOME=str(current / "complete"),
    )
    return original / "lib/rustlib/src"


async def run(cache: Path, base: Path) -> None:
    old, current = cache / "cycle09", cache / "cycle43"
    python = cache / "cycle42/venv/bin/python"
    rust_src = prepare(cache, base)
    mem, match = base / "memchr", base / "matchit"
    for folder, root in [("memchr-2.8.3", mem), ("matchit-0.8.4", match)]:
        shutil.copytree(old / "crates" / folder, root)
        assert not index_workspace(root).failed_files

    ids: dict[str, str] = {}
    cases = [
        Case(
            "rust",
            "compiler",
            f"src/arch/all/twoway.rs:{caller}",
            "src/memmem/searcher.rs:976:is_effective",
            site,
        )
        for caller, site in [("174:find_small_imp", "190:24"), ("226:find_large_imp", "240:24")]
    ]
    assert check(base) == "missing sources"
    absent = [await compare(cache, root, "absent") for root in (mem, match)]
    assert await paths(python, mem, cases, True, ids) == ["miss", "miss"]
    (base / "toolchain/lib/rustlib/src").symlink_to(rust_src, target_is_directory=True)
    assert check(base) == "ready"
    assert await paths(python, mem, cases, True, ids) == ["hit", "hit"]

    home = base / "repair"
    for folder in ("index", "cache"):
        shutil.copytree(current / "minus/registry" / folder, home / "registry" / folder)
    os.environ["CARGO_HOME"] = str(old / "cargo")
    assert check(base) == "incomplete metadata"
    baseline = [await compare(cache, root, "original") for root in (mem, match)]
    os.environ["CARGO_HOME"] = str(home)
    assert check(base) == "incomplete metadata"
    minus = [await compare(cache, root, "minus") for root in (mem, match)]
    assert minus == baseline
    (case,) = [c for c in labels() if c.language == "rust" and "57:35" in c.sites.split()]
    assert await paths(python, match, [replace(case, sites="85:45")], True, ids) == ["hit"]
    (entry,) = (current / "complete/registry/index").glob("*/.cache/mo/to/moto-rt")
    shutil.copyfile(entry, home / entry.relative_to(current / "complete"))
    assert check(base) == "ready"
    assert await paths(python, match, [replace(case, sites="57:35")], True, ids) == ["hit"]
    full = [await compare(cache, root, "repaired") for root in (mem, match)]
    assert baseline[0] == full[0] and baseline[1] == absent[1]
    gains = [
        {
            ("src/arch/all/twoway.rs", lno, col)
            for lno, col in [(190, 24), (191, 32), (240, 24), (241, 32)]
        },
        {("src/tree.rs", lno, col) for lno, col in MISSING},
    ]
    for before, after, added, total in zip(absent, full, gains, [357, 82], strict=True):
        assert len(after) == total and before.items() <= after.items()
        assert after.keys() - before.keys() == added


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
