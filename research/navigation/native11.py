"""Measure structural and semantic visibility on a disposable Rust project."""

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
from research.navigation.native10 import export, inputs
from synapse.core.index import SymbolIndex, hash_source, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_target, inspect_symbols
from synapse.core.semantics import BatchManifest, Evidence, Snapshot, load_rust_scip
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path


def run(folder: Path, binary: Path, root: Path, *, calls: bool = False) -> None:
    version = (
        subprocess.check_output([binary, "--version"], text=True)
        .strip()
        .removeprefix("rust-analyzer ")
    )
    host = subprocess.check_output(["rustc", "-vV"], text=True).split("host: ")[1].splitlines()[0]
    build = host + "/default"
    if calls:
        from research.navigation.native12 import selected_calls, settings

        assert host == "aarch64-apple-darwin"
        build = settings("default")
    (root / "Cargo.toml").write_text('[package]\nname="probe"\nversion="0.1.0"\nedition="2021"\n')
    (root / "src").mkdir()
    file = "src/lib.rs"
    caller = b"mod helper;\npub fn run() -> u32 { helper::value() }\n"
    (root / file).write_bytes(caller)
    offset = caller.index(b"value")
    path = root / "src/helper.rs"

    def save(n: int) -> float:
        temp = path.with_suffix(".tmp")
        temp.write_text(f"pub fn value() -> u32 {{ {n} }}\n")
        temp.replace(path)
        return monotonic()

    save(0)
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=root, check=True)
    stats = index_workspace(root)
    assert not stats.failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    release = Event()
    started = Event()

    def produce(
        snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        if b"{ 1 }" in sources["src/helper.rs"]:
            started.set()
            assert release.wait(10)
        if cancel.is_set():
            return {}
        if calls:
            return selected_calls(
                folder, binary, snapshot.generation, snapshot, sources, cancel, {file: {offset: 2}}
            )
        payload = export(folder, binary, root, snapshot.generation)
        return load_rust_scip(
            payload, BatchManifest(snapshot, hash_source(payload)), sources=sources
        )

    workspace = SemanticWorkspace(
        root,
        provider="rust-analyzer",
        version=version,
        inputs=lambda: (build, inputs(root)),
        produce=produce,
    )

    def await_target(n: int) -> str:
        deadline = monotonic() + 120
        while monotonic() < deadline:
            assert not workspace.error, workspace.error
            binding, reply = inspect_backend_target(
                index, workspace.at(file, offset), workspace_root=root, current=workspace.current
            )
            if binding.handle and reply:
                assert f"{{ {n} }}" in reply
                if calls:
                    assert binding.role == "call" and binding.owner_handle == owner_handle
                else:
                    assert binding.gap == "unverified-site"
                return binding.handle
            sleep(0.025)
        raise TimeoutError("No current destination")

    with index.read_session() as reads:
        (target,) = reads.list_symbols_for_file("src/helper.rs")
        owner_handle = symbol_handle(
            next(s.id for s in reads.list_symbols_for_file(file) if s.name == "run")
        )
    handle = symbol_handle(target.id)
    request = InspectRequest((handle,), focus="source")

    def visible(n: int, start: float) -> tuple[float, str]:
        while monotonic() - start < 8:
            response = inspect_symbols(index, request, workspace_root=root)
            if f"{{ {n} }}" in response:
                return monotonic() - start, response
            sleep(0.025)
        raise TimeoutError("No current source")

    try:
        status = ensure_watch_daemon(root)
        assert status.backend == "shared-events"
        baseline = {n: visible(n, save(n)) for n in (1, 2, 3, 0)}
        with workspace.watch():
            assert await_target(0) == handle
            for n in range(1, 4):
                previous = workspace.at(file, offset)
                assert previous
                start = save(n)
                assert not workspace.at(file, offset)
                structural, response = visible(n, start)
                assert response == baseline[n][1]
                if n == 1:
                    assert started.wait(5)
                    assert not workspace.at(file, offset)
                    release.set()
                assert await_target(n) == handle
                elapsed = monotonic() - start
                old, reply = inspect_backend_target(
                    index, previous, workspace_root=root, current=workspace.current
                )
                assert old.gap == "stale" and reply is None
                print(
                    json.dumps(
                        dict(
                            edit=n,
                            disabled_ms=round(baseline[n][0] * 1000, 1),
                            source_ms=round(structural * 1000, 1),
                            semantic_ms=round(elapsed * 1000, 1),
                        )
                    ),
                    flush=True,
                )
            enabled = inspect_symbols(index, request, workspace_root=root)
        assert not workspace.at(file, offset)
        assert inspect_symbols(index, request, workspace_root=root) == enabled
    finally:
        release.set()
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    observed = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(root.parent / "clean")):
        stats = index_workspace(root, force=True)
        assert not stats.failed_files and verify(root) == observed
        assert (
            inspect_symbols(
                SymbolIndex(db_path(root), read_only=True), request, workspace_root=root
            )
            == enabled
        )
    print("Structural parity verified")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        project = base / "project"
        project.mkdir()
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "store"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WATCH_EVENTS="1",
        ):
            run(
                Path(sys.argv[1]).resolve(),
                Path(sys.argv[2]).resolve(),
                project,
                calls="--calls" in sys.argv[3:],
            )
