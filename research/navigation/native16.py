"""Ordinary Rust saves with shared events and a deliberately late structural writer."""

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
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_path, inspect_symbols
from synapse.core.semantics import Evidence, RustProducer, Snapshot
from synapse.core.semantics.rust import Sites, _sites
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path


def run(root: Path, producer: RustProducer) -> None:
    version = (
        subprocess.check_output([producer.analyzer, "--version"], text=True)
        .strip()
        .removeprefix("rust-analyzer ")
    )
    src = root / "src"
    src.mkdir(parents=True)
    (root / "Cargo.toml").write_text('[package]\nname="probe"\nversion="0.1.0"\nedition="2021"\n')
    (src / "lib.rs").write_text(
        "mod worker;\nmod config;\npub fn run() -> u32 { worker::value() }\n"
    )
    dependency = src / "config.rs"
    dependency.write_text("pub const BASE: u32 = 1;\n")

    def save(n: int) -> float:
        temp = root / "save.tmp"
        temp.write_text(f"pub fn value() -> u32 {{ crate::config::BASE + {n} }}\n")
        temp.replace(src / "worker.rs")
        return monotonic()

    save(0)
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=root, check=True)
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        ids = {
            s.name: symbol_handle(s.id)
            for f in ("src/lib.rs", "src/worker.rs", "src/config.rs")
            for s in reads.list_symbols_for_file(f)
        }
    route = InspectRequest((ids["run"], ids["value"]), mode="path")
    source = InspectRequest((ids["value"],), focus="source")

    def visible(n: int, start: float) -> tuple[float, str]:
        while monotonic() - start < 10:
            reply = inspect_symbols(index, source, workspace_root=root)
            if f"BASE + {n} " in reply:
                return round((monotonic() - start) * 1000, 1), reply
            sleep(0.025)
        raise TimeoutError("Source refresh")

    waiting = Event()
    jobs: list[Snapshot] = []
    build = settings("default")

    def observed(path: Path, raw: Mapping[str, bytes], expected: Mapping[str, str]) -> Sites | None:
        result = _sites(path, raw, expected)
        if result is None:
            waiting.set()
        return result

    def produce(
        snap: Snapshot, raw: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        jobs.append(snap)
        return producer(snap, raw, cancel)

    host = SemanticWorkspace(
        root,
        provider="rust-analyzer",
        version=version,
        inputs=lambda: (build, inputs(root)),
        produce=produce,
    )

    seen: set[str] = set()

    def verified(start: float) -> float:
        while monotonic() - start < 180:
            if host.error:
                raise RuntimeError(host.error)
            wire = json.loads(
                inspect_backend_path(index, route, workspace_root=root, workspace=host)
            )
            if wire["status"] == "found":
                assert wire["coverage"]["generation"] == jobs[-1].generation
                assert jobs[-1].generation not in seen
                seen.add(jobs[-1].generation)
                assert jobs[-1].build == build
                assert [n["h"] for n in wire["nodes"]] == list(route.symbols)
                return round((monotonic() - start) * 1000, 1)
            assert wire["status"] == "unavailable", wire
            sleep(0.025)
        raise TimeoutError("Path refresh")

    def stop() -> None:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        baseline = {n: visible(n, save(n)) for n in (1, 2, 3, 0)}
        with patch("synapse.core.semantics.rust._sites", observed), host.watch():
            verified(monotonic())
            for n in (1, 2, 3):
                start = save(n)
                assert host.current() is None
                duration, reply = visible(n, start)
                assert reply == baseline[n][1]
                latency = verified(start)
                assert not waiting.is_set()
                print(
                    dict(edit=n, disabled_ms=baseline[n][0], source_ms=duration, path_ms=latency),
                    flush=True,
                )

            # Stop only this disposable project's writer to force SCIP to arrive first.
            stop()
            count = len(jobs)
            start = save(4)
            assert waiting.wait(90) and host.current() is None
            assert not host.error and len(jobs) == count + 1
            print("export waiting", round(monotonic() - start, 3), flush=True)
            assert ensure_watch_daemon(root).backend == "shared-events"
            ms, final = visible(4, start)
            latency = verified(start)
            assert len(jobs) == count + 1
            print("late writer", dict(source_ms=ms, path_ms=latency, jobs=1), flush=True)

            start = monotonic()
            dependency.write_text("pub const BASE: u32 = 2;\n")
            print("dependency_ms", verified(start), flush=True)
            start = monotonic()
            build = settings("windows")
            print("switch_ms", verified(start), flush=True)
            assert inspect_symbols(index, source, workspace_root=root) == final
        assert host.calls() is None
    finally:
        stop()
    observed_graph = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(root.parent / "clean")):
        assert not index_workspace(root, force=True).failed_files
        clean = SymbolIndex(db_path(root), read_only=True)
        assert verify(root) == observed_graph
        assert inspect_symbols(clean, source, workspace_root=root) == final
    print("Clean parity", flush=True)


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
