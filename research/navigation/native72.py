"""Evaluate per-chain diagnostic filtering in isolation from the installed Pyright worker."""

import asyncio
import json
import os
import shutil
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any
from unittest.mock import patch

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route
from research.navigation.native32 import CONFIG, LEFT
from research.navigation.native50 import runtime
from research.navigation.native51 import visible
from research.navigation.native65 import withheld
from synapse.core.semantics import Snapshot, pyright
from synapse.core.semantics.lsp import Lsp, Row
from synapse.core.watch import project_workspace, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

FILES = {
    "client.py": "from package.bridge import forward\ndef entry() -> int: return forward()\n",
    "direct.py": "from core import leaf\ndef direct() -> int: return leaf()\n",
    "local.py": "def stable() -> int: return fixed()\ndef fixed() -> int: return 7\n",
    "core.py": "def leaf() -> int: return 11\n",
    "package/bridge.py": "from core import leaf as forward\n",
    "package/__init__.py": """from . import bridge
from fallback import slower
try:
    from . import speed
    if not speed.ready:
        bridge.forward = slower
except ImportError:
    bridge.forward = slower
""",
    "package/speed.py": "ready: bool = True\n",
    "fallback.py": "def slower() -> int: return 22\n",
    "spare.py": "flag = True\n",
    "api.pyi": "def stub() -> int: ...\n",
}
FAULTS = {
    "type": 'bad: int = "wrong"\n',
    "import": "import synapse72_absent\n",
    "syntax": "if True\n    pass\n",
}
CASES = [
    (file, kind)
    for file in (
        "spare.py",
        "client.py",
        "core.py",
        "package/bridge.py",
        "api.pyi",
        "package/speed.py",
    )
    for kind in FAULTS
]
SITES = {
    "client.py": ("entry", "core.py", "leaf"),
    "direct.py": ("direct", "core.py", "leaf"),
    "local.py": ("stable", "local.py", "fixed"),
}


def fixture(root: Path) -> None:
    for name, body in FILES.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    config = json.loads(LEFT)
    del config["extraPaths"]
    (root / CONFIG).write_text(json.dumps(config))


def reference(root: Path, file: str) -> str:
    caller = SITES[file][0]
    (outcome,) = runtime(
        root,
        f"""try:
    from {Path(file).stem} import {caller}
except (ImportError, SyntaxError) as error:
    print(type(error).__name__)
else:
    def record(frame, event, arg):
        if event == "call" and frame.f_back.f_code is {caller}.__code__:
            print(frame.f_code.co_filename.rsplit("/", 1)[-1], frame.f_code.co_name)
    sys.setprofile(record)
    assert {caller}() in (7, 11, 22)
    sys.setprofile(None)
""",
    )
    return outcome


def probe(root: Path, file: str, kind: str, guarded: bool) -> Counter[str]:
    with patch.dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root)):
        host = project_workspace(root)
    assert host
    build, inputs = host._inputs()
    snap = Snapshot.capture(
        root,
        inputs,
        provider="Pyright",
        version=host._version,
        build=build,
        generation=f"{file}-{kind}",
    )
    errors: dict[str, list[str]] = {}
    chains: dict[str, set[str]] = {}
    document = pyright._document

    class Probe(Lsp):
        prefix = ""
        caller = ""

        async def request(self, method: str, params: Row | None) -> Any:
            result = await super().request(method, params)
            if method == "initialize" and params:
                self.prefix = params["rootUri"] + "/"
            if params and "textDocument" in params:
                name = params["textDocument"]["uri"].removeprefix(self.prefix)
                if method == "textDocument/diagnostic":
                    assert result["kind"] == "full"
                    codes = [
                        item.get("code", "syntax")
                        for item in result["items"]
                        if item["severity"] == 1
                    ]
                    if codes:
                        errors[name] = codes
                        # Only this disposable worker continues to hierarchy queries.
                        return {"kind": "full", "items": []}
                if method == "textDocument/prepareCallHierarchy":
                    self.caller = name
                    chains[name] = {name}
                if method == "textDocument/definition" and result:
                    chains[self.caller].update(
                        row["uri"].removeprefix(self.prefix) for row in result
                    )
            return result

    def parse(name: str, data: bytes) -> pyright._Document:
        try:
            return document(name, data)
        except ValueError as exc:
            assert name in errors and str(exc) == "Invalid Python syntax"
            return document(name, b"")

    with patch.object(pyright, "Lsp", Probe), patch.object(pyright, "_document", parse):
        batch = host._produce(snap, inputs, Event())
    assert isinstance(batch, dict) and host._inputs() == (build, inputs)
    codes = {"type": "reportAssignmentType", "import": "reportMissingImports", "syntax": "syntax"}
    assert errors == ({file: [codes[kind]]} if file else {}), errors
    offered = {}
    for (name, _), facts in batch.items():
        if facts:
            (fact,) = facts
            (dest,) = fact.targets
            assert fact.owner and fact.owner.file == name and fact.role == "call"
            chains[name].add(dest.file)
            # A re-export may carry the alias as fact.symbol.
            declaration = inputs[dest.file][dest.start : dest.end].decode()
            offered[name] = f"{dest.file} {declaration}"
    actual = {name: reference(root, name) for name in SITES}
    kept = {
        name: target for name, target in offered.items() if not chains[name].intersection(errors)
    }
    expected = {name: f"{dest} {symbol}" for name, (_, dest, symbol) in SITES.items()}
    for name in offered:
        chain = {name, SITES[name][1]}
        if name == "client.py":
            chain.add("package/bridge.py")
        assert chains[name] == chain, chains
    assert offered.items() <= expected.items()
    if not file:
        selected = {k: v for k, v in expected.items() if not guarded or k != "client.py"}
        assert offered == kept == selected
        if kind == "disabled":
            expected["client.py"] = "fallback.py slower"
        assert actual == expected, actual
    counts = Counter(offered=len(offered), kept=len(kept))
    for name, target in actual.items():
        failed = target in {"ModuleNotFoundError", "SyntaxError"}
        if not failed:
            counts["executed"] += 1
        if name in kept:
            if failed:
                counts["blocked"] += 1
            elif kept[name] == target:
                counts["correct"] += 1
            else:
                counts["wrong"] += 1
    print("probe", file, kind, errors, "actual", actual, "kept", kept, dict(counts))
    return counts


async def exercise(root: Path, python: Path, guarded: bool) -> None:
    await asyncio.to_thread(probe, root, "", "baseline", guarded)
    async with session(python, root, root, True) as client:
        names = ["entry", "direct", "stable", "leaf", "fixed", "slower"]
        ids = orient_handles(await call(client, None, terms=names))
        handles = {name: key for (name, _, _), key in ids.items()}
        pairs = [[handles[caller], handles[symbol]] for caller, _, symbol in SITES.values()]
        generations = set()

        async def verify() -> str:
            current = [
                await route(client, pair, [line], "Pyright")
                for pair, line in zip(pairs, (2, 2, 1), strict=True)
                if not guarded or pair != pairs[0]
            ]
            if guarded:
                await withheld(client, pairs[0], current[0])
            assert len(set(current)) == 1 and current[0] not in generations
            generations.add(current[0])
            return current[0]

        await verify()
        total: Counter[str] = Counter()
        for file, kind in CASES:
            change = FILES[file] + FAULTS[kind]
            if file == "package/speed.py" and kind == "type":
                change = FILES[file].replace("True", '""')
            save(root / file, change)
            await withheld(client, pairs[2])
            counts = await asyncio.to_thread(probe, root, file, kind, guarded)
            total.update(counts)
            for pair in pairs:
                await withheld(client, pair)
            await visible(client, handles["stable"], "return fixed()")
            save(root / file, FILES[file])
            await verify()
            print("restored", file, kind, len(generations))
        if guarded:
            assert total == Counter(offered=35, kept=33, executed=45, correct=33), total
        else:
            assert total == Counter(
                offered=50, kept=42, executed=45, correct=39, wrong=2, blocked=1
            )
        print("totals", dict(total), "generations", len(generations))

        speed = "package/speed.py"
        save(root / speed, FILES[speed].replace("True", "False"))
        await asyncio.to_thread(probe, root, "", "disabled", guarded)
        current = await verify()
        await withheld(client, [handles["entry"], handles["slower"]], current)
        save(root / speed, FILES[speed])
        await verify()
        assert len(generations) == len(CASES) + 3
        print("clean switch and repair", len(generations))


async def run(build: Path, base: Path, guarded: bool) -> None:
    root = base / "fixture"
    fixture(root)
    data = base / "data"
    shutil.copytree(build.parent / "cycle32/tools/node_modules/pyright", data / "pyright")
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)):
        try:
            await exercise(root, build / "venv/bin/python", guarded)
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(
            run(Path(sys.argv[1]).resolve(), Path(tmp).resolve(), "--guarded" in sys.argv[2:])
        )
