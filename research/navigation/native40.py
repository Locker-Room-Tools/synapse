"""Replay compiler-selected inputs and automatic refresh on trusted TypeScript fixtures."""

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, current_thread, main_thread
from time import monotonic, sleep
from unittest.mock import patch

from research.navigation.inputs40 import MANIFEST, Inputs, Tree, inventory, selected
from research.navigation.native25 import save
from research.navigation.native38 import BAD, CLIENT, CONFIG, IMPORT, PACKAGE, TYPES, compiler
from research.navigation.native39 import PROBE
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_path, inspect_symbols
from synapse.core.semantics import Evidence, Snapshot, TypeScriptCalls
from synapse.core.watch import SemanticWorkspace
from synapse.core.watch.project import _inputs
from synapse.core.workspace import db_path


def exercise(root: Path, modules: Path) -> None:
    node = shutil.which("node")
    assert node
    lib = modules / "typescript/lib"
    query = TypeScriptCalls(
        Path(node).resolve(), Path("backends/typescript/calls.cjs").resolve(), lib / "typescript.js"
    )
    (root / "src").mkdir(parents=True)
    (root / CLIENT).write_text(IMPORT)
    (root / MANIFEST).write_text(CONFIG)
    package = root / "package.json"
    package.write_text('{"type":"commonjs"}')
    deps = root / "node_modules"
    codec = deps / PACKAGE
    meta = codec / "package.json"
    alternate = codec / "types/alternate.d.cts"
    attempts = 0
    analyzed: list[str] = []
    late = Event()

    def discover(tree: Tree) -> dict[str, bytes]:
        nonlocal attempts
        assert current_thread() is not main_thread()
        attempts += 1
        try:
            data = json.loads(
                subprocess.check_output(
                    [query.node, PROBE, query.compiler, root],
                    input=b"null",
                    timeout=30,
                    stderr=subprocess.PIPE,
                )
            )
        except subprocess.CalledProcessError as exc:
            if b"ERR_ENCODING_INVALID_ENCODED_DATA" in exc.stderr:
                raise ValueError("Invalid selected UTF-8") from exc
            raise
        raw = selected(tree, data["trace"])
        if late.is_set():
            save(meta, redirect)
            late.clear()
        return raw

    def produce(
        snap: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        assert current_thread() is not main_thread()
        analyzed.append(snap.generation)
        return query(snap, sources, cancel)

    with ThreadPoolExecutor(max_workers=1) as pool:
        for label in ("small", "materialized"):
            if label == "small":
                shutil.copytree(modules / PACKAGE, codec)
            else:
                shutil.rmtree(deps)
                shutil.copytree(modules, deps)
            tree = inventory(root)
            try:
                whole = _inputs(root, MANIFEST)
            except ValueError as exc:
                assert label == "materialized" and "capture limit" in str(exc)
            else:
                assert label == "small" and len(whole) == 35
            raw = pool.submit(discover, tree).result(timeout=35)
            assert len(raw) == 7 and sum(map(len, raw.values())) == 4733
            print(
                label,
                len(tree),
                "entries",
                sum(tree.values()),
                "dirs",
                len(raw),
                "reads",
                sum(map(len, raw.values())),
                "bytes",
            )

        original = meta.read_text()
        redirect = original.replace("./types/sourcemap-codec.d.cts", "./types/alternate.d.cts")
        assert original != redirect
        alternate.write_text(TYPES)
        assert not index_workspace(root).failed_files
        index = SymbolIndex(db_path(root), read_only=True)
        with index.read_session() as reads:
            ids = {s.name: symbol_handle(s.id) for s in reads.list_symbols_for_file(CLIENT)}
        pair = ids["entry"], ids["total"]
        req = InspectRequest(pair, mode="path", focus="source")
        inputs = Inputs(root, pool, discover)
        host = SemanticWorkspace(
            root, provider="TypeScript", version=query.VERSION, inputs=inputs, produce=produce
        )
        published: set[str] = set()

        def wait_for_rejection(reason: str) -> None:
            deadline = monotonic() + 10
            while host.error != reason:
                assert monotonic() < deadline and not host.calls(), (reason, host.error)
                sleep(0.02)

        def withdrawn(reason: str = "") -> None:
            assert not host.calls() and not host.current()
            page = json.loads(inspect_backend_path(index, req, workspace_root=root, workspace=host))
            assert page["status"] == "unavailable" and "hops" not in page
            source = json.loads(
                inspect_symbols(
                    index, InspectRequest(pair[:1], focus="source"), workspace_root=root
                )
            )
            assert "total(decode(value))" in source["symbols"][0]["src"]["text"]
            if reason:
                wait_for_rejection(reason)

        def check(label: str, error: str = "") -> Snapshot | None:
            files = compiler(root, lib / "tsc.js", error=error)
            deadline = monotonic() + 35
            if error:
                while not (host.error and "exited with status" in host.error):
                    assert monotonic() < deadline, (label, host.error)
                    sleep(0.03)
                withdrawn()
                print(label, error, "withdrawn")
                return None
            while not (snap := host.current()):
                assert monotonic() < deadline, (label, host.error)
                sleep(0.03)
            assert not host.error and snap.generation not in published
            published.add(snap.generation)
            names = set(dict(snap.hashes))
            assert {name for name in names if name.endswith((".ts", ".cts", ".mts"))} == files
            before = attempts, len(analyzed)
            page = json.loads(inspect_backend_path(index, req, workspace_root=root, workspace=host))
            assert page["status"] == "found" and [h["line"] for h in page["hops"]] == [2]
            assert host.at(CLIENT, IMPORT.index("total(")) and host.current() == snap
            assert before == (attempts, len(analyzed))
            print(label, len(published), "generation", len(names), "inputs", sorted(files))
            return snap

        late.set()
        with host.watch(events=False):
            deadline = monotonic() + 35
            while late.is_set():
                assert monotonic() < deadline, host.error
                sleep(0.03)
            check("redirect during discovery")
            assert attempts == 4 and len(analyzed) == 1
            save(alternate, BAD)
            withdrawn()
            check("incompatible replacement", "TS2345")
            alternate.write_bytes(b"\xff")
            withdrawn("Invalid selected UTF-8")
            print("invalid selected bytes rejected during discovery")
            save(alternate, TYPES)
            check("same-name repair")
            near = root / "src/node_modules" / PACKAGE
            near.mkdir(parents=True)
            (near / "package.json").write_text('{"types":"./index.d.ts"}')
            (near / "index.d.ts").write_text(TYPES)
            withdrawn()
            check("nearer package")
            shutil.rmtree(root / "src/node_modules")
            withdrawn()
            check("nearer removed")
            stash = root.parent / "stash"
            codec.rename(stash)
            withdrawn()
            check("missing package", "TS2307")
            stash.rename(codec)
            save(meta, original)
            check("original export")
            nested = codec / MANIFEST
            nested.write_text("{}")
            withdrawn("Nested project")
            nested.unlink()
            check("nested config removed")
            package.unlink()
            withdrawn("Missing root package boundary")
            package.write_text('{"type":"module"}')
            snap = check("new root boundary")
            assert snap and any(name.endswith(".d.mts") for name, _ in snap.hashes)
            before = attempts, len(analyzed)
            unused = deps / "typescript/lib/typescript.js"
            assert unused.stat().st_size > 8 * 1024 * 1024
            unused.write_bytes(b"\xff")
            assert host.current() == snap and host.calls()
            assert before == (attempts, len(analyzed))
            print("unused non-UTF8 replacement preserved generation")
            moved = root.parent / "moved"
            root.rename(moved)
            root.mkdir()
            assert not host.calls() and not host.current()
            wait_for_rejection("Workspace replaced")
            print("root replacement withdrawn")
        print(
            len(published), "published", len(analyzed), "analyzed", attempts - 2, "live discoveries"
        )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ, SYNAPSE_DATA_DIR=str(base / "data"), SYNAPSE_NO_IGNORE_BOOTSTRAP="1"
        ):
            exercise(base / "project", Path(sys.argv[1]).resolve() / "cycle31/tools/node_modules")
