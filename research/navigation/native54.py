"""Bounded selective reads with a fresh compiler or a persistent Language Service."""

import json
import shutil
import sys
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from typing import Any
from unittest.mock import patch
from uuid import uuid4

from research.navigation.native25 import group_exists, save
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
from research.navigation.native51 import FILES
from research.navigation.native52 import BLUE, GREEN
from research.navigation.native52 import CLIENT as LOCAL
from research.navigation.worker53 import Worker
from synapse.core.semantics import Snapshot, TypeScriptCalls
from synapse.core.watch.semantic import Batch
from synapse.core.watch.typescript import MAX_BYTES, Project, TypeScriptWorkspace, _discover

MODES = ("fresh", "reset", "stamps", "renew")
ALTERNATE = f"node_modules/{PACKAGE}/types/alternate.d.cts"


class Discovery(Worker):
    script = Path(__file__).with_name("service54.cjs").resolve()
    transferred = 0

    def collect(
        self,
        project: Project,
        action: str,
        read: Callable[[str], str],
        cancel: Event,
    ) -> dict[str, Any]:
        tree = {
            name: "" if directory else str(project.stamps[name])
            for name, directory in project.tree.items()
        }

        self.transferred = 0

        def checked(name: str) -> str:
            try:
                text = read(name)
            except ValueError as exc:
                exc.add_note(name)
                raise
            self.transferred += len(text.encode())
            return text

        return self.request(
            uuid4().hex, tree, workspace=project.root, action=action, read=checked, cancel=cancel
        )


def fixture(root: Path, cache: Path) -> None:
    (root / "src/choice").mkdir(parents=True)
    (root / MANIFEST).write_text(CONFIG)
    (root / "package.json").write_text('{"type":"commonjs"}')
    (root / CLIENT).write_text(IMPORT)
    (root / "src/local.ts").write_text(LOCAL)
    (root / "src/leaf.ts").write_text(FILES["leaf.ts"])
    (root / "src/choice/index.ts").write_text(BLUE)
    shutil.copytree(cache / "cycle31/tools/node_modules", root / "node_modules")


def edits(root: Path) -> Iterator[tuple[str, str, str]]:
    package = root / "node_modules" / PACKAGE
    meta = package / "package.json"
    original = meta.read_text()
    alternate = root / ALTERNATE
    redirect = original.replace("./types/sourcemap-codec.d.cts", "./types/alternate.d.cts")
    assert original != redirect
    decl = "sourcemap-codec.d.cts"
    alternate.write_text(TYPES)
    yield "initial", decl, "blue"
    yield "unchanged", decl, "blue"
    save(meta, redirect)
    yield "redirect", alternate.name, "blue"
    near = root / "src/choice.ts"
    save(near, GREEN.replace("../", "./"))
    yield "nearer", alternate.name, "green"
    near.unlink()
    yield "remove", alternate.name, "blue"
    save(alternate, BAD)
    yield "broken", alternate.name, "2345"
    save(alternate, TYPES)
    yield "repair", alternate.name, "blue"
    save(meta, original)
    alternate.write_bytes(b"\xff")
    yield "invalid-old", decl, "blue"
    save(alternate, TYPES)
    save(meta, redirect)
    yield "reselect", alternate.name, "blue"
    save(meta, original)
    with alternate.open("wb") as stream:
        stream.truncate(MAX_BYTES)
    yield "large-old", decl, "blue"


def measure(
    query: TypeScriptCalls, project: Project, worker: Discovery, mode: str
) -> tuple[dict[str, bytes], dict[str, Any]]:
    def discover(
        base: Path, tree: Mapping[str, bool], read: Callable[[str], str], cancel: Event
    ) -> bytes:
        assert base == project.root and tree == project.tree
        return json.dumps(worker.collect(project, mode, read, cancel)).encode()

    with patch.object(TypeScriptCalls, "discover", side_effect=discover):
        sources, raw = _discover(query, project, Event())
    return sources, json.loads(raw)


def compare(root: Path, query: TypeScriptCalls) -> None:
    with ExitStack() as stack:
        workers = {
            m: stack.enter_context(closing(Discovery(root, query.compiler, idle=30))) for m in MODES
        }
        for label, decl, expected in edits(root):
            assert (root / CLIENT).read_text() == IMPORT and (
                root / "src/local.ts"
            ).read_text() == LOCAL
            project = Project.scan(root)
            assert project.exceeds_capture_limit()
            if label == "initial":
                print("inventory", len(project.tree), sum(x[2] for x in project.stamps.values()))
            tsc = compiler(
                root,
                query.compiler.with_name("tsc.js"),
                error="TS2345" if expected.isdigit() else "",
            )
            fresh: dict[str, Any] = {}
            selected: dict[str, bytes] = {}
            for mode, worker in workers.items():
                retained = mode in ("stamps", "renew")
                reject = retained and label in ("invalid-old", "large-old")
                try:
                    sources, row = measure(query, project, worker, mode)
                except ValueError as exc:
                    assert reject and exc.__notes__ == [ALTERNATE], (label, mode, exc)
                    assert (
                        isinstance(exc, UnicodeDecodeError)
                        if label == "invalid-old"
                        else str(exc) == "Content limit"
                    )
                    assert not group_exists(worker.pids[-1])
                    print(label, mode, "failed after", worker.transferred, "bytes", str(exc))
                    continue
                assert not reject
                assert worker.transferred == sum(map(len, sources.values())) <= MAX_BYTES
                evidence = row["evidence"]
                if mode == "fresh":
                    selected, fresh = sources, evidence
                    assert any(name.endswith("/" + decl) for name in selected)
                    assert {
                        file.removeprefix(str(root) + "/")
                        for file in fresh["files"]
                        if file.startswith(str(root) + "/")
                    } == tsc
                    if expected.isdigit():
                        assert [i[4] for i in fresh["issues"]] == [int(expected)]
                        assert fresh["calls"] is None
                    else:
                        assert not fresh["issues"]
                        calls = fresh["calls"]
                        assert sorted(
                            (c["owner"]["text"], c["target"]["text"]) for c in calls if "owner" in c
                        ) == [("entry", "total"), ("invoke", expected)]
                        assert sorted(c["site"]["text"] for c in calls if "owner" not in c) == [
                            "decode",
                            "work",
                        ]
                assert evidence == fresh and selected.items() <= sources.items()
                extra = set(sources) - set(selected)
                if retained and label == "redirect":
                    assert extra == {
                        f"node_modules/{PACKAGE}/types/{name}.d.cts"
                        for name in ("sourcemap-codec", "range-mappings", "scopes")
                    }
                else:
                    assert not extra
                print(
                    label,
                    mode,
                    len(sources),
                    worker.transferred,
                    round(row["ms"], 1),
                    "extra",
                    len(extra),
                )
            if label == "repair":
                for m, w in workers.items():
                    mem = w.request("after-repair", {}, action="memory")
                    print(
                        m,
                        "warm heap/RSS MiB",
                        *(round(mem[k] / 2**20, 1) for k in ("heapUsed", "rss")),
                    )
            if expected.isdigit():
                try:
                    _discover(query, project, Event())
                except ValueError as exc:
                    assert "Rejected TypeScript" in str(exc)
                else:
                    raise AssertionError("Invalid project admitted")
            else:
                captured, payload = _discover(query, project, Event())
                assert selected == captured and json.loads(payload)["calls"] == fresh["calls"]
        for mode, worker in workers.items():
            assert len(worker.pids) == (2 if mode in ("stamps", "renew") else 1)
        meta = root / "node_modules" / PACKAGE / "package.json"
        original = meta.read_text()
        save(meta, original.replace("./types/sourcemap-codec.d.cts", "./types/alternate.d.cts"))
        oversized = Project.scan(root)
        for mode, worker in workers.items():
            try:
                measure(query, oversized, worker, mode)
            except ValueError as exc:
                assert str(exc) == "Content limit" and exc.__notes__ == [ALTERNATE]
                assert not group_exists(worker.pids[-1])
            else:
                raise AssertionError("Oversized selected declaration admitted")
        save(meta, original)
        print("all four arms rejected the oversized declaration when selected")


def lifecycle(root: Path, query: TypeScriptCalls) -> None:
    selected, payload = _discover(query, Project.scan(root), Event())
    host = TypeScriptWorkspace(root, query)
    worker = Discovery(root, query.compiler, idle=30)
    decode = query.decode_export
    replace, pause, waiting = Event(), Event(), Event()
    leaf = root / "src/leaf.ts"

    def discover(
        base: Path, tree: Mapping[str, bool], read: Callable[[str], str], cancel: Event
    ) -> bytes:
        project = Project.scan(base)
        assert base == root and tree == project.tree

        def delayed(name: str) -> str:
            text = read(name)
            if pause.is_set() and name == CLIENT:
                pause.clear()
                waiting.set()
                assert cancel.wait(10)
            return text

        row = worker.collect(project, "stamps", delayed, cancel)
        assert row["evidence"]["calls"] == json.loads(payload)["calls"]
        return json.dumps(dict(version=query.VERSION, calls=row["evidence"]["calls"])).encode()

    def before_publish(
        snap: Snapshot, sources: Mapping[str, bytes], texts: Mapping[str, str], raw: bytes
    ) -> tuple[Batch, frozenset[str] | None]:
        assert sources == selected
        batch = decode(snap, sources, texts, raw)
        if replace.is_set():
            replace.clear()
            save(leaf, FILES["leaf.ts"])
            pause.set()
        return batch

    def ready() -> str:
        deadline = monotonic() + 10
        while (calls := host.calls()) is None:
            assert monotonic() < deadline, host.error
            sleep(0.02)
        assert len(calls.outgoing) == 2 and dict(calls.excluded) == {"unavailable": 2}
        assert set(dict(calls.snapshot.hashes)) == set(selected)
        return calls.snapshot.generation

    with (
        closing(worker),
        patch.object(TypeScriptCalls, "discover", side_effect=discover),
        patch.object(TypeScriptCalls, "decode_export", side_effect=before_publish),
        host.watch(events=False),
    ):
        first = ready()
        host.invalidate()
        warm = ready()
        assert first != warm and len(worker.pids) == 1
        pid = worker.pids[0]
        replace.set()
        save(leaf, FILES["leaf.ts"])
        assert host.current() is None
        assert waiting.wait(10), host.error
        assert not host.calls() and not host.current()
        host.invalidate()
        assert ready() not in (first, warm)
        assert not group_exists(pid) and len(worker.pids) == 2
        print(
            "warm snapshot validated, replacements rejected, pending read cancelled and recovered"
        )


def run(root: Path, cache: Path) -> None:
    node = shutil.which("node")
    assert node
    query = TypeScriptCalls(
        Path(node).resolve(),
        Path("backends/typescript/calls.cjs").resolve(),
        cache / "cycle31/tools/node_modules/typescript/lib/typescript.js",
    )
    fixture(root, cache)
    compare(root, query)
    lifecycle(root, query)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp).resolve(), Path(sys.argv[1]).resolve())
