"""Separate Pyright document scope from CPython import selection in a local fixture."""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any
from unittest.mock import patch

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route
from research.navigation.native32 import CLIENT, CONFIG, LEFT
from research.navigation.native50 import runtime
from research.navigation.native51 import visible
from research.navigation.native65 import withheld
from synapse.core.semantics import Snapshot, pyright
from synapse.core.semantics.lsp import Lsp, Row
from synapse.core.watch import project_workspace, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

CHOICES = {"left": 11, "right": 22}
FILES = {
    CLIENT: """from delivery import dispatch
from quiet import quiet_value
def entry() -> int: return dispatch()
""",
    **{
        f"{folder}/delivery.py": f"""def dispatch() -> int: return leaf()
def leaf() -> int: return {value}
"""
        for folder, value in CHOICES.items()
    },
    "quiet.py": "def quiet_value() -> int: return 7",
    "spare.py": """def spare() -> int: return spare_leaf()
def spare_leaf() -> int: return 33
""",
    "types_only.pyi": "def stubbed() -> int: ...",
}


def compare(root: Path, paths: list[str], broken: bool = False) -> None:
    target = f"{paths[0]}/delivery.py"
    output = runtime(
        root,
        f"""sys.path[1:1] = {paths!r}
import client
print(client.dispatch.__code__.co_filename)
print(client.entry(), client.quiet_value())
print('spare' in sys.modules)
""",
    )
    assert output == [str(root / target), f"{CHOICES[paths[0]]} 7", "False"], output
    with patch.dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root)):
        host = project_workspace(root)
    assert host
    build, inputs = host._inputs()
    assert set(inputs) == {*FILES, CONFIG}
    assert json.loads(inputs[CONFIG])["extraPaths"] == paths
    snapshot = Snapshot.capture(
        root, inputs, provider="Pyright", version=host._version, build=build, generation="probe"
    )
    opened: list[str] = []
    diagnostics: list[str] = []
    errors: list[tuple[str, str]] = []

    class Observed(Lsp):
        prefix = ""

        async def send(self, **fields: Any) -> None:
            if fields.get("method") == "textDocument/didOpen":
                doc = fields["params"]["textDocument"]
                file = doc["uri"].removeprefix(self.prefix)
                assert doc["text"].encode() == inputs[file]
                opened.append(file)
            await super().send(**fields)

        async def request(self, method: str, params: Row | None) -> Any:
            result = await super().request(method, params)
            if method == "initialize" and params:
                self.prefix = params["rootUri"] + "/"
            if method == "textDocument/diagnostic" and params:
                file = params["textDocument"]["uri"].removeprefix(self.prefix)
                diagnostics.append(file)
                assert result["kind"] == "full"
                errors.extend(
                    (file, item["code"]) for item in result["items"] if item["severity"] == 1
                )
            return result

    with patch.object(pyright, "Lsp", Observed):
        try:
            batch = host._produce(snapshot, inputs, Event())
        except ValueError as exc:
            assert broken and str(exc) == "Pyright reported project errors", exc
            assert opened == sorted(FILES) and diagnostics[-1] == "spare.py", diagnostics
            assert errors == [("spare.py", "reportReturnType")], errors
            print("diagnostic", errors, "CPython still selected", target)
            return
    assert not broken and not errors and isinstance(batch, dict)
    assert opened == diagnostics == sorted(FILES), (opened, diagnostics)
    assert host._inputs() == (build, inputs)
    edges = {}
    for (file, _), facts in batch.items():
        (fact,) = facts
        (dest,) = fact.targets
        assert fact.owner and fact.owner.file == file and fact.role == "call"
        edges[file] = (dest.file, fact.symbol)
    assert len(batch) == 4 and edges == {
        CLIENT: (target, "dispatch"),
        "left/delivery.py": ("left/delivery.py", "leaf"),
        "right/delivery.py": ("right/delivery.py", "leaf"),
        "spare.py": ("spare.py", "spare_leaf"),
    }, edges
    print(paths, "CPython", output, "opened", opened, "Pyright", edges)


async def exercise(root: Path, python: Path) -> None:
    def configure(paths: list[str]) -> None:
        save(root / CONFIG, json.dumps(json.loads(LEFT) | {"extraPaths": paths}))

    configure(["left", "right"])
    async with session(python, root, root, True) as client:
        names = ["entry", "dispatch", "leaf", "quiet_value", "spare", "spare_leaf"]
        ids = orient_handles(await call(client, None, terms=names))
        entry = ids["entry", CLIENT, 3]
        quiet = ids["quiet_value", "quiet.py", 1]
        spare = [ids[name, "spare.py", line] for line, name in enumerate(names[-2:], 1)]
        generations = set()

        async def verify(paths: list[str]) -> None:
            await asyncio.to_thread(compare, root, paths)
            current = await route(client, spare, [1], "Pyright")
            assert current not in generations
            generations.add(current)
            for folder, value in CHOICES.items():
                file = f"{folder}/delivery.py"
                pair = [ids["dispatch", file, 1], ids["leaf", file, 2]]
                assert await route(client, pair, [1], "Pyright") == current
                if folder == paths[0]:
                    assert await route(client, [entry, *pair], [3, 1], "Pyright") == current
                else:
                    for key in pair:
                        raw = await withheld(client, [entry, key], current)
                        assert "outside_build" not in json.loads(raw)["coverage"]
                await visible(client, pair[1], f"return {value}")
            await withheld(client, [quiet, entry], current)
            print("installed", paths, current)

        await verify(["left", "right"])
        for paths in (["right", "left"], ["right"]):
            configure(paths)
            await verify(paths)
        save(root / "spare.py", FILES["spare.py"].replace("33", '"broken"'))
        selected = [entry, ids["dispatch", "right/delivery.py", 1]]
        await withheld(client, selected)
        await visible(client, spare[1], '"broken"')
        await asyncio.to_thread(compare, root, ["right"], True)
        await withheld(client, selected)
        await visible(client, entry, "dispatch()")
        save(root / "spare.py", FILES["spare.py"])
        await verify(["right"])
        configure(["left", "right"])
        await verify(["left", "right"])
        assert all((root / file).read_text() == body for file, body in FILES.items())


async def run(build: Path, base: Path) -> None:
    root = base / "fixture"
    for file, body in FILES.items():
        path = root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    data = base / "data"
    shutil.copytree(build.parent / "cycle32/tools/node_modules/pyright", data / "pyright")
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)):
        try:
            await exercise(root, build / "venv/bin/python")
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
