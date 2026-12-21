"""Replay a trusted, isolated TypeScript project against tsc and emitted JavaScript."""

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
from research.navigation.native18 import elapsed
from research.navigation.native25 import save
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_path, inspect_symbols
from synapse.core.semantics import Evidence, Snapshot, TypeScriptCalls, bind
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

CLIENT = "src/client.ts"
BARREL = "src/barrel.ts"
BLUE = 'export { work as execute } from "./blue";'
GREEN = BLUE.replace("blue", "green")
BASE = '{"compilerOptions":{"module":"NodeNext","strict":true,"types":[],"customConditions":[]}}'
ALT = BASE.replace('"customConditions":[]', '"customConditions":["alternate"]')
CLIENT_TEXT = """import { execute as launch } from "#route";
export function entry() { return bridge(); }
function bridge() { /* 🧭 */ return launch("ok"); }
interface Service { ping(): number }
class A { ping() { return 1; } }
class B { ping() { return 2; } }
function unused() { return 3; }
function controls(x: A | B, service: Service) {
    const method = x.ping;
    const nested = () => unused();
    registerSingleton("service", A);
    x.ping();
    service.ping();
    parseInt("1");
}
declare function registerSingleton(key: string, impl: new () => Service): void;
"""


def fixture(root: Path) -> None:
    (root / "src").mkdir(parents=True)
    (root / "package.json").write_text(
        '{"imports":{"#route":{"alternate":"./src/other.js","default":"./src/barrel.js"}}}'
    )
    (root / "tsconfig.json").write_text('{"extends":"./base.json","include":["src/client.ts"]}')
    (root / "base.json").write_text(BASE)
    (root / BARREL).write_text(BLUE)
    (root / "src/other.ts").write_text(BLUE)
    (root / CLIENT).write_bytes(CLIENT_TEXT.replace("\n", "\r\n").encode("utf-8-sig"))
    for name in ("blue", "green"):
        (root / f"src/{name}.ts").write_text(
            "export function work(x: string): string;\n"
            "export function work(x: number): string;\n"
            f'export function work(x: string | number) {{ return "{name}"; }}\n'
        )
    (root / "excluded.ts").write_text("const rejected: number = false;")


def compiler(root: Path, query: TypeScriptCalls) -> None:
    fixture(root)
    tsc = query.compiler.parent / "tsc.js"
    for barrel, base, expected in (
        (BLUE, BASE, "blue"),
        (GREEN, BASE, "green"),
        (GREEN, ALT, "blue"),
    ):
        (root / BARREL).write_text(barrel)
        (root / "base.json").write_text(base)
        files = subprocess.check_output(
            [query.node, tsc, "-p", ".", "--listFiles"], cwd=root, text=True
        )
        local = {Path(p).name for p in files.splitlines() if p.startswith(str(root) + "/")}
        assert local == {
            "client.ts",
            "other.ts" if base == ALT else "barrel.ts",
            expected + ".ts",
        }, local
        flags = ["--conditions=alternate"] if base == ALT else []
        output = subprocess.check_output(
            [query.node, *flags, "-e", 'console.log(require("./src/client.js").entry())'],
            cwd=root,
            text=True,
        ).strip()
        assert output == expected, output
        print("tsc", sorted(local), "node", output, flush=True)
    (root / CLIENT).write_text(CLIENT_TEXT.replace('launch("ok")', "launch(false)"))
    bad = subprocess.run(
        [query.node, tsc, "-p", ".", "--noEmit"], cwd=root, capture_output=True, text=True
    )
    assert bad.returncode and "TS2769" in bad.stdout, bad.stdout
    print("tsc rejected mismatched overload")


def run(base: Path, query: TypeScriptCalls) -> None:
    root = base / "live"
    fixture(root)
    caller = (root / CLIENT).read_bytes()
    options = root / "base.json"
    barrel = root / BARREL

    def inputs() -> tuple[str, dict[str, bytes]]:
        return "tsconfig.json", {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*")
            if p.suffix in {".ts", ".json"}
        }

    late = Event()

    def produce(
        snap: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        batch = query(snap, sources, cancel)
        if late.is_set() and batch:
            assert batch[CLIENT, caller.index(b"launch(")][0].targets[0].file == "src/blue.ts"
            save(options, BASE)
            late.clear()
        return batch

    host = SemanticWorkspace(
        root, provider="TypeScript", version="6.0.3", inputs=inputs, produce=produce
    )
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        ids = {
            (file, s.start_line): symbol_handle(s.id)
            for file in (CLIENT, "src/blue.ts", "src/green.ts")
            for s in reads.list_symbols_for_file(file)
            if s.name in {"entry", "bridge", "work", "controls", "unused", "ping"}
        }
    entry, bridge, controls = ids[CLIENT, 2], ids[CLIENT, 3], ids[CLIENT, 8]
    targets = {name: ids[f"src/{name}.ts", 3] for name in ("blue", "green")}

    def path(start: str, end: str) -> dict[str, object]:
        req = InspectRequest((start, end), mode="path", focus="source")
        return dict(
            json.loads(inspect_backend_path(index, req, workspace_root=root, workspace=host))
        )

    def source() -> None:
        wire = inspect_symbols(
            index, InspectRequest((bridge,), focus="source"), workspace_root=root
        )
        assert 'launch("ok")' in json.loads(wire)["symbols"][0]["src"]["text"]

    def withheld() -> None:
        gap = path(entry, bridge)
        assert gap["status"] == "unavailable" and not {"nodes", "src", "hops"}.intersection(gap), (
            gap
        )
        source()

    def check(label: str, expected: str, start: float) -> Snapshot:
        count = 0
        while not (current := host.current()):
            assert elapsed(start) < 35000, (label, host.error)
            source()
            count += 1
            sleep(0.05)
        assert not host.error and (root / CLIENT).read_bytes() == caller
        calls = host.calls()
        assert calls and len(calls.outgoing) == 2 and dict(calls.excluded) == {"unavailable": 5}, (
            calls
        )
        for spelling, owner, target in (
            (b"bridge(", entry, bridge),
            (b"launch(", bridge, targets[expected]),
        ):
            offset = caller.index(spelling)
            (fact,) = host.at(CLIENT, offset)
            assert (
                fact.site.original[0]
                == len(caller[:offset].decode("utf-8-sig").encode("utf-16-le")) // 2
            )
            with index.read_session() as reads:
                bound = bind(reads, fact, current)
                assert bound.call_site and bound.handle == target and bound.owner_handle == owner, (
                    bound
                )
        assert not host.at(CLIENT, caller.index(b"ping;"))
        for line in (5, 6, 7):
            assert path(controls, ids[CLIENT, line])["status"] == "not-found"
        for name, handle in targets.items():
            reply = path(entry, handle)
            if name != expected:
                assert reply["status"] == "not-found", reply
                continue
            assert reply["status"] == "found" and reply["src"], reply
            nodes, hops = reply["nodes"], reply["hops"]
            assert isinstance(nodes, list) and isinstance(hops, list)
            assert [n["h"] for n in nodes] == [entry, bridge, handle], reply
            for hop, line, token in zip(hops, (2, 3), (b"bridge(", b"launch("), strict=True):
                pos = caller.index(token)
                assert (hop["res"], hop["file"], hop["line"], hop["column"]) == (
                    "backend",
                    CLIENT,
                    line,
                    pos - caller.rfind(b"\n", 0, pos),
                ), hop
        print(label, expected, elapsed(start), "ms", count, "source reads", flush=True)
        return current

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch():
            first = check("initial", "blue", monotonic())
            start = monotonic()
            save(barrel, GREEN)
            withheld()
            changed = check("barrel only", "green", start)
            start = monotonic()
            save(options, ALT)
            withheld()
            switched = check("inherited config only", "blue", start)
            package = root / "package.json"
            original = package.read_text()
            start = monotonic()
            save(package, original.replace("other.js", "barrel.js"))
            withheld()
            redirected = check("package imports only", "green", start)
            save(package, original)
            withheld()
            restored = check("package restored", "blue", monotonic())
            save(options, "{")
            withheld()
            start = monotonic()
            while not host.error:
                assert elapsed(start) < 35000
                sleep(0.02)
            withheld()
            print("invalid config withheld", host.error)
            save(options, ALT)
            recovered = check("recovered", "blue", monotonic())
            late.set()
            host.invalidate()
            start = monotonic()
            while late.is_set():
                assert elapsed(start) < 35000, host.error
                sleep(0.02)
            withheld()
            final = check("late reply", "green", start)
            snapshots = (first, changed, switched, redirected, restored, recovered, final)
            assert len({s.generation for s in snapshots}) == len(snapshots)
            assert (
                switched.hashes == restored.hashes == recovered.hashes
                and changed.hashes == final.hashes
            )
            batch = query(final, inputs()[1], Event())
            excluded = {
                caller.index(b"registerSingleton("),
                caller.index(b"parseInt("),
                caller.index(b"x.ping(") + 2,
                caller.index(b"service.ping(") + 8,
                caller.index(b"unused();"),
            }
            assert {offset for (_, offset), facts in batch.items() if not facts} == excluded
            assert len(batch) == 7 and all(host.at(*site) == facts for site, facts in batch.items())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    graph = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "clean")):
        assert not index_workspace(root, force=True).failed_files and verify(root) == graph
    print("clean parity", len(batch), "sites")
    build, raw = inputs()
    raw[CLIENT] = caller.replace(b'launch("ok")', b"launch(false)")
    bad = Snapshot.capture(
        root, raw, provider=final.provider, version=final.version, build=build, generation="bad"
    )
    try:
        query(bad, raw, Event())
    except RuntimeError as exc:
        assert "exited with status" in str(exc)
    else:
        raise AssertionError("Published invalid overload")
    print("mismatched overload withheld")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        query = TypeScriptCalls(*(Path(arg).resolve() for arg in sys.argv[1:]))
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_WATCH_EVENTS="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        ):
            run(base, query)
            compiler(base / "compiler", query)
