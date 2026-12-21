"""Trace and replay TypeScript host operations on disposable offline fixtures."""

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from typing import Any
from unittest.mock import patch

from research.navigation.native38 import (
    BAD,
    CLIENT,
    CONFIG,
    IMPORT,
    MANIFEST,
    PACKAGE,
    TYPES,
    compiler,
)
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_path
from synapse.core.semantics import Evidence, Snapshot, TypeScriptCalls
from synapse.core.watch import SemanticWorkspace
from synapse.core.watch.project import _inputs
from synapse.core.workspace import db_path

type Trace = list[list[Any]]
PROBE = Path(__file__).with_name("inputs39.cjs").resolve()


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
    (root / "package.json").write_text('{"type":"commonjs"}')
    deps = root / "node_modules"
    codec = deps / PACKAGE
    shutil.copytree(modules / PACKAGE, codec)

    def probe(trace: Trace | None = None, reject: str = "") -> Any:
        result = subprocess.run(
            [query.node, PROBE, query.compiler, root],
            input=json.dumps(trace),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if reject:
            assert result.returncode and f"Error: {reject}" in result.stderr, result.stderr
            return None
        result.check_returncode()
        return json.loads(result.stdout)

    def sources(trace: Trace) -> dict[str, bytes]:
        return {
            name: text.encode() for op, name, text in trace if op == "read" and text is not None
        }

    def rejected(raw: dict[str, bytes], reason: str) -> None:
        attempt = subprocess.run(
            [query.node, query.helper, query.compiler],
            input=query.request(root, {n: v.decode() for n, v in raw.items()}),
            capture_output=True,
            timeout=30,
        )
        assert attempt.returncode and f"Error: {reason}".encode() in attempt.stderr, attempt.stderr

    def check(label: str, code: int = 0, *, implementation: bool = False) -> Trace:
        data = probe()
        trace: Trace = data["trace"]
        raw = sources(trace)
        assert not probe(trace)
        assert data["bytes"] == sum(map(len, raw.values()))
        assert [d[0] for d in data["diagnostics"]] == ([code] if code else []), data["diagnostics"]
        selected = compiler(root, lib / "tsc.js", error=f"TS{code}" if code else "")
        assert selected == set(data["selected"]) and selected <= raw.keys()
        if data["probes"] < len(trace):
            assert trace[-1][:2] == ["read", "package.json"]
            rejected(sources(trace[:-1]), "Missing root package boundary")
            print("extra boundary", label, len(raw["package.json"]))
        print(label, len(raw), data["bytes"], len(trace), data["names"], code, sorted(selected))
        if code or implementation:
            if implementation:
                rejected(raw, "Expected package declarations")
            else:
                rejected(raw, "Uncaptured module" if code == 2307 else f"Unchecked project {code}")
            return trace
        snapshot = Snapshot.capture(
            root,
            raw,
            provider="TypeScript",
            version=query.VERSION,
            build=MANIFEST,
            generation=label,
        )
        batch = query(snapshot, raw, Event())
        assert len(batch) == 2 and not batch[CLIENT, IMPORT.index("decode(")]
        (fact,) = batch[CLIENT, IMPORT.index("total(")]
        assert fact.owner and fact.targets[0].file == CLIENT
        assert (
            [fact.owner.start, fact.site.start, fact.targets[0].start]
            == data["route"]
            == [IMPORT.index("entry("), IMPORT.index("total("), IMPORT.rindex("total(")]
        )
        return trace

    def layout(label: str) -> Trace:
        files = [p for p in root.rglob("*") if p.is_file()]
        print(label, len(files), sum(p.stat().st_size for p in files))
        return check(label)

    baseline = layout("small")
    assert len(_inputs(root, MANIFEST)) == 35
    nested = codec / MANIFEST
    nested.write_text("{}")
    assert not probe(baseline)
    try:
        _inputs(root, MANIFEST)
    except ValueError as exc:
        assert "nested project" in str(exc)
    else:
        raise AssertionError("Expected nested project rejection")
    nested.unlink()
    print("nested config invisible to compiler checks")
    shutil.rmtree(deps)
    shutil.copytree(modules, deps)
    assert layout("materialized") == baseline
    shutil.rmtree(deps)
    shutil.copytree(modules, deps, symlinks=True)
    links = sorted(p.relative_to(root).as_posix() for p in deps.rglob("*") if p.is_symlink())
    assert links and not probe(baseline)
    print("unobserved links", links)
    print("operations", [(op, name, bool(value)) for op, name, value in baseline])

    def added(name: str, text: str, expected: str) -> Path:
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        delta = probe(baseline)
        assert delta and not any(op == "read" for op, _ in delta)
        assert expected in {op for op, _ in delta}
        print("unchanged reads", name, delta)
        return file

    boundary = added("src/package.json", '{"type":"module"}', "file")
    esm = check("esm")
    assert any(name.endswith(".d.mts") for name in sources(esm))
    boundary.unlink()
    extra = added("src/extra.ts", 'const broken: number = "x";', "list")
    check("new root file", 2322)
    extra.unlink()
    candidate = added(
        f"node_modules/{PACKAGE}/types/range-mappings.cts",
        (codec / "types/range-mappings.d.cts").read_text(),
        "file",
    )
    assert candidate.relative_to(root).as_posix() in sources(
        check("implementation", implementation=True)
    )
    candidate.unlink()
    nearer = added(f"src/node_modules/{PACKAGE}/index.d.ts", BAD, "dir")
    (nearer.parent / "package.json").write_text('{"types":"./index.d.ts"}')
    check("nearer", 2345)
    nearer.write_text(TYPES)
    near = check("repaired")
    shutil.rmtree(root / "src/node_modules")
    assert probe(near) and not probe(baseline)

    meta = codec / "package.json"
    original = meta.read_text()
    alternate = codec / "types/alternate.d.cts"
    alternate.write_text(TYPES)
    assert not probe(baseline)
    meta.write_text(original.replace("./types/sourcemap-codec.d.cts", "./types/alternate.d.cts"))
    assert probe(baseline) == [["read", meta.relative_to(root).as_posix()]]
    redirected = check("redirect")
    assert alternate.relative_to(root).as_posix() in sources(redirected)
    alternate.write_text(BAD)
    assert probe(redirected)
    check("bad declaration", 2345)
    alternate.write_text(TYPES)
    stash = root.parent / "stash"
    codec.rename(stash)
    assert probe(redirected)
    missing = check("missing", 2307)
    codec.symlink_to(stash, target_is_directory=True)
    probe(missing, reject="Linked input")
    probe(reject="Linked input")
    codec.unlink()
    stash.rename(codec)
    meta.write_text(original)
    assert probe(missing) and check("restored") == baseline

    def inputs() -> tuple[str, dict[str, bytes]]:
        if probe(baseline):
            raise ValueError("Observation changed")
        return MANIFEST, sources(baseline)

    pending = Event()
    generations: list[str] = []

    def delayed(
        snapshot: Snapshot, raw: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        generations.append(snapshot.generation)
        batch = query(snapshot, raw, cancel)
        if len(generations) == 1:
            boundary.write_text('{"type":"module"}')
            pending.set()
        return batch

    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        ids = {s.name: symbol_handle(s.id) for s in reads.list_symbols_for_file(CLIENT)}
    req = InspectRequest((ids["entry"], ids["total"]), mode="path", focus="source")
    host = SemanticWorkspace(
        root, provider="TypeScript", version=query.VERSION, inputs=inputs, produce=delayed
    )
    with host.watch(events=False):
        assert pending.wait(30)
        deadline = monotonic() + 30
        while host.error != "Observation changed":
            assert monotonic() < deadline, host.error
            sleep(0.02)
        assert not host.current() and not host.calls()
        boundary.unlink()
        while not (current := host.current()):
            assert monotonic() < deadline, host.error
            sleep(0.02)
        assert len(set(generations)) == 2 and current.generation == generations[1]
        page = json.loads(inspect_backend_path(index, req, workspace_root=root, workspace=host))
        assert page["status"] == "found" and [h["line"] for h in page["hops"]] == [2]
        boundary.write_text('{"type":"module"}')
        assert not host.calls() and not host.current()
    print("superseded result withheld, fresh path recovered, published path withdrawn")
    boundary.unlink()
    with (root / CLIENT).open("wb") as file:
        file.truncate(8 * 1024 * 1024 + 1)
    probe(reject="Byte limit")
    probe(baseline, reject="Byte limit")
    (root / CLIENT).write_text(IMPORT)
    for n in range(2049):
        (root / "src" / str(n)).touch()
    probe(reject="Listing limit")
    probe(baseline, reject="Listing limit")
    print("byte and listing bounds enforced")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ, SYNAPSE_DATA_DIR=str(base / "data"), SYNAPSE_NO_IGNORE_BOOTSTRAP="1"
        ):
            exercise(base / "project", Path(sys.argv[1]).resolve() / "cycle31/tools/node_modules")
