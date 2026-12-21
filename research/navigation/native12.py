"""Explicit rust-analyzer batch and point checks against independent Cargo labels."""

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from research.engine.rust50 import Declaration, check_start
from research.navigation.cargo09 import capture
from research.navigation.hierarchy12 import query
from research.navigation.native10 import CONTROLS, export, inputs
from synapse.core.index import SymbolIndex, hash_source, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_backend_target
from synapse.core.semantics import BatchManifest, Evidence, Snapshot, load_rust_scip, rust_call
from synapse.core.watch import SemanticWorkspace
from synapse.core.workspace import db_path

# One-based caller declaration lines and callee tokens, in the cycle 10 fixture order.
SELECTORS = {
    "matchit": ((39,), b"insert"),
    "memchr": ((44, 44, 44, 44), b"do_packed_search"),
    "foldhash": ((22,), b"folded_multiply"),
    "bytes": ((990, 1189, 1267), b"ptr_map"),
    "httparse": ((911, 1012, 1012), b"match_"),
}


def settings(mode: str) -> str:
    if mode not in {"default", "windows", "minimal"}:
        raise ValueError(mode)
    target = "x86_64-pc-windows-gnu" if mode == "windows" else "aarch64-apple-darwin"
    defaults = mode != "minimal"
    options = dict(
        cargo=dict(
            target=target,
            noDefaultFeatures=not defaults,
            allTargets=False,
            cfgs=["debug_assertions"],
            buildScripts=dict(enable=True),
        ),
        cfg=dict(setTest=False),
        procMacro=dict(enable=False),
        checkOnSave=False,
    )
    return json.dumps(options, sort_keys=True)


def selected_calls(
    folder: Path,
    binary: Path,
    prefix: str,
    snap: Snapshot,
    data: Mapping[str, bytes],
    cancel: Event,
    by_file: dict[str, dict[int, int]],
) -> dict[tuple[str, int], tuple[Evidence, ...]]:
    root = snap.root
    options = json.loads(snap.build)
    config = folder / (prefix + ".config")
    config.write_text(snap.build)
    payload = export(folder, binary, root, prefix, config=config)
    uses = load_rust_scip(payload, BatchManifest(snap, hash_source(payload)), sources=data)
    selected = {}
    for file, sites in by_file.items():
        if cancel.is_set():
            return {}
        groups, inactive = asyncio.run(
            query(
                root,
                binary,
                options,
                data,
                file,
                set(sites.values()),
                folder / (prefix + "." + Path(file).stem + ".lsp.log"),
            )
        )
        for offset, declaration in sites.items():
            owner, edges = groups.get(declaration, (None, []))
            selected[file, offset] = tuple(
                rust_call(f, snap, data, owner=owner, outgoing=edges, inactive=inactive)
                for f in uses.get((file, offset), ())
            )
    return selected


def run(folder: Path, binary: Path, name: str, mode: str) -> None:
    (root,) = (folder / "crates").glob(name + "-[0-9]*")
    prefix = name + "." + mode
    file, lines = CONTROLS[name]
    owners, token = SELECTORS[name]
    requested = settings(mode)
    switch = Event()
    if mode == "default":
        switch.set()
    pending = Event()
    previous: list[Snapshot] = []
    version = (
        subprocess.check_output([binary, "--version"], text=True)
        .strip()
        .removeprefix("rust-analyzer ")
    )
    sources = inputs(root)
    positions = []
    raw = sources[file].splitlines(keepends=True)
    for line in lines:
        column = raw[line - 1].index(token)
        positions.append((sum(map(len, raw[: line - 1])) + column, column + 1))

    sites = {offset: owner for (offset, _), owner in zip(positions, owners, strict=True)}

    def produce(
        snap: Snapshot, data: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        selected = selected_calls(folder, binary, prefix, snap, data, cancel, {file: sites})
        if snap.build != requested:
            previous.append(snap)
            pending.set()
            if not cancel.wait(10):
                raise TimeoutError("Configuration change missed")
        return selected

    stats = index_workspace(root)
    assert not stats.failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    workspace = SemanticWorkspace(
        root,
        provider="rust-analyzer",
        version=version,
        inputs=lambda: (requested if switch.is_set() else settings("default"), inputs(root)),
        produce=produce,
    )
    with workspace.watch():
        deadline = monotonic() + 180
        while not switch.is_set() and not pending.wait(0.05):
            if workspace.error is not None or monotonic() > deadline:
                raise RuntimeError(workspace.error or "timeout")
        switch.set()
        while not workspace.current():
            if workspace.error is not None or monotonic() > deadline:
                raise RuntimeError(workspace.error or "timeout")
            sleep(0.05)
        current = workspace.current()
        assert current and current.build == requested
        if mode != "default":
            assert len(previous) == 1 and previous[0].generation != current.generation
        results = []
        for offset, _ in positions:
            facts = workspace.at(file, offset)
            binding, reply = inspect_backend_target(
                index, facts, workspace_root=root, current=workspace.current
            )
            results.append((binding, reply))
            print(prefix, offset, binding, flush=True)
    assert inputs(root) == sources
    labels = folder / (prefix + ".rustc.labels")
    target = json.loads(requested)["cargo"]["target"]
    defaults = mode != "minimal"
    with patch.dict(os.environ, CARGO_BUILD_TARGET=target):
        capture(root, labels, False, defaults)
    assert inputs(root) == sources
    data = json.loads(labels.read_text())
    calls = {tuple(k): c for k, c in data["calls"]}
    negatives = {
        "memchr.default": {80, 91, 115},
        "memchr.windows": {115, 135},
        "foldhash.default": {65},
    }
    with index.read_session() as reads:
        for line, (_, col), (binding, reply) in zip(lines, positions, results, strict=True):
            call = calls.get((file, line, col))
            assert [file, line, col] not in data["ambiguous"]
            if line in negatives.get(prefix, set()):
                assert call is None
                assert binding.gap == "inactive-site" and reply is None, (prefix, line, binding)
                continue
            assert (
                call
                and binding.role == "call"
                and reply
                and json.loads(reply)["symbols"][0]["h"] == binding.handle
            ), (prefix, line, binding)
            for role, handle in (("caller", binding.owner_handle), ("target", binding.handle)):
                decl = call[role]
                (symbol,) = [
                    s
                    for s in reads.list_symbols_for_file(decl["path"])
                    if symbol_handle(s.id) == handle
                ]
                assert (symbol.name, symbol.end_byte, symbol.kind) == (
                    decl["name"],
                    decl["end"],
                    decl["kind"],
                )
                assert (
                    check_start(Declaration(**decl), symbol.start_byte, sources[decl["path"]])
                    != "miss"
                ), (
                    prefix,
                    line,
                    role,
                    decl["offset"],
                    symbol.start_byte,
                )
    print(prefix, "checked", len(lines), flush=True)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit("Expected scratch directory, rust-analyzer binary and case names")
    for key in sys.argv[3:]:
        name, mode = key.split(".")
        run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), name, mode)
