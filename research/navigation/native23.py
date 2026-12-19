"""Check a forwarded Cargo feature against the compiler and live Rust paths."""

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from research.engine.worktree_seed import verify
from research.navigation.native10 import inputs
from research.navigation.native12 import settings
from research.navigation.paths14 import live
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_path, inspect_symbols
from synapse.core.semantics import Evidence, RustProducer, Snapshot
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

CLIENT = "client/src/lib.rs"
ENGINE = "engine/src/lib.rs"
FEATURE = "client/accelerate"
ABSENT = "client/absent"


def setup(root: Path) -> None:
    for crate in ("engine", "client"):
        (root / crate / "src").mkdir(parents=True)
        extras = (
            """[dependencies]
engine = { path = "../engine" }
[features]
accelerate = ["engine/fast"]
"""
            if crate == "client"
            else "[features]\nfast = []\n"
        )
        (root / crate / "Cargo.toml").write_text(f"""[package]
name = "{crate}"
version = "0.1.0"
edition = "2021"
{extras}""")
    (root / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["client", "engine"]\nresolver = "2"\n'
    )
    (root / CLIENT).write_text("pub fn run() -> u32 { engine::choose() }\n")
    (root / "client/src/main.rs").write_text('fn main() { println!("{}", client::run()); }\n')
    (root / ENGINE).write_text("""#[cfg(feature = "fast")]
mod fast;
#[cfg(not(feature = "fast"))]
mod slow;
pub fn choose() -> u32 {
    #[cfg(feature = "fast")]
    { fast::value() }
    #[cfg(not(feature = "fast"))]
    { slow::value() }
}
""")
    for name, value in (("slow", 11), ("fast", 22)):
        (root / f"engine/src/{name}.rs").write_text(f"pub fn value() -> u32 {{ {value} }}\n")
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=root, check=True)


def configuration(fast: bool) -> str:
    options = json.loads(settings("default"))
    options["cargo"]["features"] = [FEATURE] if fast else []
    return json.dumps(options, sort_keys=True)


def compiler(root: Path, fast: bool) -> None:
    cargo = json.loads(configuration(fast))["cargo"]
    args = ["--features", FEATURE] if fast else []
    output = subprocess.check_output(
        ["cargo", "run", "--frozen", "-q", "--target", cargo["target"], "-p", "client", *args],
        cwd=root,
        text=True,
    ).strip()
    assert output == ("22" if fast else "11")
    deps = (Path(os.environ["CARGO_TARGET_DIR"]) / cargo["target"] / "debug/client.d").read_text()
    assert ("engine/src/fast.rs" in deps) == fast
    assert ("engine/src/slow.rs" in deps) != fast
    print("compiler", args, output, flush=True)


def run(root: Path, producer: RustProducer) -> None:
    setup(root)
    raw = inputs(root)
    for fast in (False, True):
        compiler(root, fast)
    rejected = subprocess.run(
        ["cargo", "check", "--frozen", "--features", ABSENT],
        cwd=root,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert rejected.returncode and ABSENT in rejected.stderr, rejected.stderr
    assert inputs(root) == raw
    version = (
        subprocess.check_output([producer.analyzer, "--version"], text=True)
        .strip()
        .removeprefix("rust-analyzer ")
    )
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        ids = {
            (f, s.name): symbol_handle(s.id)
            for f in raw
            if f.endswith(".rs")
            for s in reads.list_symbols_for_file(f)
        }
    start = ids[CLIENT, "run"]
    via = ids[ENGINE, "choose"]
    slow = ids["engine/src/slow.rs", "value"]
    fast_end = ids["engine/src/fast.rs", "value"]
    source = InspectRequest((start, via), focus="source")
    baseline = inspect_symbols(index, source, workspace_root=root)
    assert "engine::choose()" in baseline and "fast::value()" in baseline
    build = configuration(False)
    race = Event()
    late: list[Snapshot] = []

    def produce(
        snap: Snapshot, data: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        nonlocal build
        batch = producer(snap, data, cancel)
        if race.is_set() and not late and batch:
            assert snap.build == configuration(True)
            late.append(snap)
            build = configuration(False)
        return batch

    host = SemanticWorkspace(
        root,
        provider="rust-analyzer",
        version=version,
        inputs=lambda: (build, inputs(root)),
        produce=produce,
    )
    seen: set[str] = set()
    route = InspectRequest((via, slow), mode="path")

    def wait(label: str, fast: bool | None) -> None:
        begin = monotonic()
        reads_count = 0
        while True:
            assert inspect_symbols(index, source, workspace_root=root) == baseline
            reads_count += 1
            if (snap := host.current()) is not None:
                break
            if fast is None and host.error:
                assert host.error == "Cargo feature selection failed", host.error
                wire = json.loads(
                    inspect_backend_path(index, route, workspace_root=root, workspace=host)
                )
                assert wire["status"] == "unavailable" and "hops" not in wire
                print(label, host.error, flush=True)
                return
            assert monotonic() - begin < 180, (label, host.error)
            sleep(0.05)
        assert fast is not None and snap.build == configuration(fast) and snap not in late
        assert snap.generation not in seen
        seen.add(snap.generation)
        selected, other = (fast_end, slow) if fast else (slow, fast_end)
        paths = live(root, host, snap, [(start, selected), (start, other), (via, other)])
        expected = [
            (start, via, CLIENT, 1, (31,)),
            (via, selected, ENGINE, 7 if fast else 9, (13,)),
        ]
        assert paths == [expected, [], []], paths
        excluded = raw[ENGINE].rindex(b"value") if fast else raw[ENGINE].index(b"value")
        assert all(f.role == "inactive" for f in host.at(ENGINE, excluded))
        assert inputs(root) == raw and host.current() == snap
        print(label, "ms", round((monotonic() - begin) * 1000, 1), "reads", reads_count, flush=True)

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch():
            wait("initial", False)
            build = configuration(True)
            assert host.current() is None
            wait("forwarded", True)
            build = configuration(True).replace(FEATURE, ABSENT)
            assert host.current() is None
            wait("invalid", None)
            build = configuration(True)
            wait("restored", True)
            race.set()
            host.invalidate()
            wait("late reply and revert", False)
            assert len(late) == 1 and late[0].generation not in seen
        assert host.calls() is None
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    graph = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(root.parent / "clean")):
        assert not index_workspace(root, force=True).failed_files and verify(root) == graph
        index = SymbolIndex(db_path(root), read_only=True)
        with host.watch(events=False):
            wait("clean", False)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WATCH_EVENTS="1",
        ):
            run(base / "project", RustProducer(*(Path(s).resolve() for s in sys.argv[1:4])))
