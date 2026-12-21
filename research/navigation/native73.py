"""Compare installed Pyright path selection across reads and writes to a re-export."""

import asyncio
import os
import shutil
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from research.navigation import native72
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route
from research.navigation.native51 import visible
from research.navigation.native65 import withheld
from synapse.core.semantics import Snapshot, pyright
from synapse.core.semantics.lsp import Lsp, Row
from synapse.core.watch import project_workspace, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

INIT = "package/__init__.py"
SPEED = "package/speed.py"
BRIDGE = "package/bridge.py"
OTHER = "package/other.py"
BASE = "from . import bridge, other\nfrom fallback import slower\n"
READ = BASE + "seen = bridge.forward\n"
EDITS = [
    ("alias", INIT, BASE),
    ("read", INIT, READ),
    ("other", INIT, READ + "other.forward = slower\n"),
    ("write", INIT, BASE + "bridge.forward = slower\n"),
    ("conditional", INIT, native72.FILES[INIT]),
    ("disabled", SPEED, "ready: bool = False\n"),
    ("restore", INIT, BASE),
]


def inspect(root: Path, state: str) -> None:
    with patch.dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root)):
        host = project_workspace(root)
    assert host
    build, inputs = host._inputs()
    snap = Snapshot.capture(
        root, inputs, provider="Pyright", version=host._version, build=build, generation=state
    )
    original = pyright._calls

    async def observe(
        client: Lsp, snapshot: Snapshot, docs: dict[str, pyright._Document]
    ) -> pyright.Batch:
        batch = await original(client, snapshot, docs)
        prefix = next(uri.removesuffix(INIT) for uri in docs if uri.endswith("/" + INIT))

        async def query(method: str, file: str, line: int, column: int) -> list[Row]:
            params = pyright._position(prefix + file, (line, column))
            if method == "references":
                params["context"] = {"includeDeclaration": True}
            return await client.request("textDocument/" + method, params) or []

        refs = await query("references", "client.py", 0, 27)
        (module,) = await query("definition", "client.py", 0, 13)
        assert module["uri"] == prefix + BRIDGE
        for line, text in enumerate(inputs[INIT].decode().splitlines()):
            if ".forward" not in text:
                continue
            column = text.index("forward")

            attr = (line, column, line, column + len("forward"))
            assert any(
                row["uri"] == prefix + INIT and pyright._span(row["range"]) == attr for row in refs
            )
            marks = await query("documentHighlight", INIT, line, column)
            (kind,) = [row["kind"] for row in marks if pyright._span(row["range"]) == attr]
            (dest,) = await query("definition", INIT, line, column)
            (receiver,) = await query(
                "definition", INIT, line, text.index("other" if "other" in text else "bridge")
            )
            assert dest["uri"] == prefix + "core.py"
            assert kind == (2 if text.startswith("seen") else 3)
            assert receiver["uri"] == prefix + (OTHER if "other" in text else BRIDGE)
            print("signal", state, text.strip(), kind, receiver == module)
        return batch

    with patch.object(pyright, "_calls", observe):
        host._produce(snap, inputs, Event())
    assert host._inputs() == (build, inputs)


async def exercise(root: Path, python: Path, guarded: bool) -> None:
    native72.fixture(root)
    (root / OTHER).write_text(native72.FILES[BRIDGE])
    (root / INIT).write_text(BASE)
    counts: Counter[str] = Counter()
    async with session(python, root, root, True) as client:
        names = ["entry", "direct", "stable", "leaf", "fixed", "slower"]
        ids = orient_handles(await call(client, None, terms=names))
        h = {name: key for (name, _, _), key in ids.items()}
        generations = set()
        for state, file, body in EDITS:
            if state != "alias":
                save(root / file, body)
            if guarded and state in ("read", "other", "write"):
                await asyncio.to_thread(inspect, root, state)
            actual = {name: native72.reference(root, name) for name in native72.SITES}
            redirected = state in ("write", "disabled")
            assert actual == {
                "client.py": "fallback.py slower" if redirected else "core.py leaf",
                "direct.py": "core.py leaf",
                "local.py": "local.py fixed",
            }, actual
            generation = await route(client, [h["direct"], h["leaf"]], [2], "Pyright")
            assert generation not in generations
            generations.add(generation)
            assert await route(client, [h["stable"], h["fixed"]], [1], "Pyright") == generation
            counts["matched"] += 2
            pair = [h["entry"], h["leaf"]]
            if guarded and state in ("write", "conditional", "disabled"):
                await withheld(client, pair, generation)
                counts["avoided" if redirected else "lost"] += 1
            else:
                assert await route(client, pair, [2], "Pyright") == generation
                counts["wrong" if redirected else "matched"] += 1
            await withheld(client, [h["entry"], h["slower"]], generation)
            await visible(client, h["entry"], "return forward()")
            print("installed", guarded, state, actual["client.py"], dict(counts))
        assert counts == (
            Counter(matched=18, avoided=2, lost=1) if guarded else Counter(matched=19, wrong=2)
        )
        assert (root / "client.py").read_text() == native72.FILES["client.py"]


async def run(build: Path, base: Path) -> None:
    data = base / "data"
    shutil.copytree(build.parent / "cycle32/tools/node_modules/pyright", data / "pyright")
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)):
        for path in (build.parent / "cycle72", build):
            root = base / path.name
            try:
                await exercise(root, path / "venv/bin/python", path == build)
            finally:
                request_watch_stop(root)
                assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
