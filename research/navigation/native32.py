"""Cross-check explicit Pyright calls against a fixed CPython import replay."""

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
from synapse.core.semantics import Evidence, PyrightCalls, Snapshot, bind
from synapse.core.watch import SemanticWorkspace, ensure_watch_daemon, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

CLIENT = "client.py"
CONFIG = "pyrightconfig.json"
EXPORT = "left/delivery/__init__.py"
BLUE = "from .blue import work as execute\n"
GREEN = BLUE.replace("blue", "green")
LEFT = json.dumps(
    dict(
        pythonVersion=f"{sys.version_info.major}.{sys.version_info.minor}",
        extraPaths=["left"],
        typeCheckingMode="basic",
    )
)
RIGHT = LEFT.replace("left", "right")
TARGETS = {
    "blue": "left/delivery/blue.py",
    "green": "left/delivery/green.py",
    "red": "right/delivery/red.py",
}
CALLER = '''from delivery import execute as launch
from support import convert, wrapped, A, B, Port
from library import stubbed
def entry(): return bridge()
def bridge():
    """🧭"""; return launch(42)
def typed(): return convert("ok")
def unused(): return 42
def controls(x: A | B, port: Port):
    method = x.ping
    nested = lambda: unused()
    x.ping()
    port.ping()
    wrapped()
    stubbed()
    return len("ok")
'''
SUPPORT = """from typing import Protocol, overload
@overload
def convert(x: str) -> str: ...
@overload
def convert(x: int) -> int: ...
def convert(x: int | str) -> int | str: return x
class Port(Protocol):
    def ping(self) -> int: ...
class A:
    def ping(self) -> int: return 1
class B:
    def ping(self) -> int: return 2
def decorate(fn): return lambda: 5
@decorate
def wrapped(): return 7
"""


def fixture(root: Path) -> None:
    for color, file in TARGETS.items():
        dest = root / file
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(f'def work(x: int) -> str: return "{color}"\n')
    (root / CONFIG).write_text(LEFT)
    (root / EXPORT).write_text(BLUE)
    (root / "right/delivery/__init__.py").write_text(BLUE.replace("blue", "red"))
    (root / CLIENT).write_bytes(CALLER.replace("\n", "\r\n").encode("utf-8-sig"))
    (root / "support.py").write_text(SUPPORT)
    (root / "library.pyi").write_text("def stubbed() -> int: ...\n")
    (root / "library.py").write_text("def stubbed() -> int: return 1\n")


def runtime(root: Path) -> None:
    fixture(root)
    for folder, export, expected in (
        ("left", BLUE, "blue"),
        ("left", GREEN, "green"),
        ("right", GREEN, "red"),
    ):
        (root / EXPORT).write_text(export)
        script = """import sys
sys.path[:0] = [".", sys.argv[1]]
import client
print(client.entry(),client.typed(),client.wrapped())
"""
        output = subprocess.check_output(
            [sys.executable, "-I", "-S", "-B", "-c", script, folder], cwd=root, text=True
        )
        assert output.strip() == f"{expected} ok 5", output
        print("CPython", output.strip())


def run(base: Path, query: PyrightCalls) -> None:
    root = base / "live"
    fixture(root)
    marker = base / "executed"
    (root / "sitecustomize.py").write_text(f"open({str(marker)!r}, 'w').close()\n")
    caller = (root / CLIENT).read_bytes()
    config, export = root / CONFIG, root / EXPORT

    def inputs() -> tuple[str, dict[str, bytes]]:
        return sys.executable, {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*")
            if p.suffix in (".py", ".pyi") or p.name == CONFIG
        }

    late = Event()

    def produce(
        snap: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        batch = query(snap, sources, cancel)
        if late.is_set() and batch:
            assert batch[CLIENT, caller.index(b"launch(")][0].targets[0].file == TARGETS["red"]
            save(config, LEFT)
            late.clear()
        return batch

    host = SemanticWorkspace(
        root, provider="Pyright", version=query.VERSION, inputs=inputs, produce=produce
    )
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_path(root), read_only=True)
    with index.read_session() as reads:
        ids = {
            (file, s.start_line): symbol_handle(s.id)
            for file in (CLIENT, "support.py", "library.py", *TARGETS.values())
            for s in reads.list_symbols_for_file(file)
            if s.name
            in {
                "entry",
                "bridge",
                "typed",
                "unused",
                "controls",
                "convert",
                "ping",
                "wrapped",
                "stubbed",
                "work",
            }
        }
    entry, bridge, typed, unused, controls = [ids[CLIENT, line] for line in (4, 5, 7, 8, 9)]
    targets = {name: ids[file, 1] for name, file in TARGETS.items()}
    convert = ids["support.py", 6]

    def path(start: str, end: str) -> dict[str, object]:
        req = InspectRequest((start, end), mode="path", focus="source")
        return dict(
            json.loads(inspect_backend_path(index, req, workspace_root=root, workspace=host))
        )

    def source() -> None:
        wire = inspect_symbols(
            index, InspectRequest((bridge,), focus="source"), workspace_root=root
        )
        assert "launch(42)" in json.loads(wire)["symbols"][0]["src"]["text"]

    def withheld() -> None:
        reply = path(entry, bridge)
        assert reply["status"] == "unavailable" and not {"nodes", "src", "hops"}.intersection(
            reply
        ), reply
        source()

    def check(label: str, color: str, start: float, *, stub: bool = True) -> Snapshot:
        count = 0
        while not (current := host.current()):
            assert elapsed(start) < 35000, (label, host.error)
            source()
            count += 1
            sleep(0.05)
        assert not host.error and (root / CLIENT).read_bytes() == caller
        batch = host.calls()
        assert batch and len(batch.outgoing) == (3 if stub else 4)
        assert dict(batch.excluded) == {"unavailable": 3 if stub else 2}
        reply = path(entry, targets[color])
        assert reply["status"] == "found" and reply["src"], reply
        nodes, hops = reply["nodes"], reply["hops"]
        assert isinstance(nodes, list) and isinstance(hops, list)
        assert [node["h"] for node in nodes] == [entry, bridge, targets[color]], reply
        direct = path(typed, convert)
        assert direct["status"] == "found" and isinstance(direct["hops"], list), direct
        expected = (
            (b"bridge()", entry, bridge),
            (b"launch(", bridge, targets[color]),
            (b"convert(", typed, convert),
        )
        for hop, (token, owner, target) in zip(hops + direct["hops"], expected, strict=True):
            offset = caller.index(token)
            (fact,) = host.at(CLIENT, offset)
            line = caller.count(b"\n", 0, offset)
            start_byte = caller.rfind(b"\n", 0, offset) + 1
            col = len(caller[start_byte:offset].decode().encode("utf-16-le")) // 2
            assert fact.site.original[:2] == (line, col)
            assert (hop["res"], hop["file"], hop["line"], hop["column"]) == (
                "backend",
                CLIENT,
                line + 1,
                offset - start_byte + 1,
            )
            with index.read_session() as reads:
                bound = bind(reads, fact, current)
                assert bound.call_site and bound.handle == target and bound.owner_handle == owner, (
                    bound
                )
        for name, handle in targets.items():
            if name != color:
                assert path(entry, handle)["status"] == "not-found"
        for line in (3, 5):
            assert path(typed, ids["support.py", line])["status"] == "not-found"
        stub_route = path(controls, ids["library.py", 1])
        assert stub_route["status"] == ("not-found" if stub else "found"), stub_route
        for handle in (
            unused,
            *(ids["support.py", line] for line in (8, 10, 12, 15)),
        ):
            assert path(controls, handle)["status"] == "not-found"
        print(label, color, elapsed(start), "ms", count, "source reads", flush=True)
        return current

    try:
        assert ensure_watch_daemon(root).backend == "shared-events"
        with host.watch():
            first = check("initial", "blue", monotonic())
            start = monotonic()
            save(export, GREEN)
            withheld()
            changed = check("re-export only", "green", start)
            start = monotonic()
            save(config, RIGHT)
            withheld()
            switched = check("search path only", "red", start)
            stub_file = root / "library.pyi"
            declaration = stub_file.read_text()
            start = monotonic()
            stub_file.unlink()
            withheld()
            exposed = check("stub removed", "red", start, stub=False)
            start = monotonic()
            save(stub_file, declaration)
            withheld()
            hidden = check("stub restored", "red", start)
            right = root / "right/delivery/__init__.py"
            original = right.read_text()
            save(right, "from .missing import work as execute\n")
            withheld()
            start = monotonic()
            while not host.error:
                assert elapsed(start) < 35000
                sleep(0.025)
            assert host.error == "Pyright reported project errors", host.error
            withheld()
            print("broken import withheld")
            save(right, original)
            recovered = check("recovered", "red", monotonic())
            late.set()
            host.invalidate()
            start = monotonic()
            while late.is_set():
                assert elapsed(start) < 35000, host.error
                sleep(0.02)
            withheld()
            final = check("late reply", "green", start)
            snapshots = (first, changed, switched, exposed, hidden, recovered, final)
            assert len({s.generation for s in snapshots}) == len(snapshots)
            assert (
                final.hashes == changed.hashes
                and recovered.hashes == hidden.hashes == switched.hashes
            )
            fresh = query(final, inputs()[1], Event())
            assert len(fresh) == 6 and all(host.at(*site) == facts for site, facts in fresh.items())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    assert not marker.exists()
    graph = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "clean")):
        assert not index_workspace(root, force=True).failed_files and verify(root) == graph
    print("clean parity", len(fresh), "sites")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        query = PyrightCalls(*(Path(arg).resolve() for arg in sys.argv[1:]))
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WATCH_EVENTS="1",
        ):
            runtime(base / "runtime")
            run(base, query)
