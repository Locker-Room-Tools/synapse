"""Check Python method callers with CPython and the installed server."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route, unavailable
from research.navigation.native32 import CONFIG
from research.navigation.native34 import labels
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

CLIENT = """from typing import Callable
from gateway import run

class Client:
    def run(self) -> int:
        return run()
    def shadow(self, run: Callable[[], int]) -> int:
        return run()
    def nested(self) -> int:
        def inner() -> int: return run()
        return inner()
    @staticmethod
    def decorated() -> int: return run()
    def dispatch(self) -> int: return self.run()
"""
IDNA = """from idna import codec
from types import FrameType
def record(frame: FrameType, event: str, arg: object) -> None:
    caller = frame.f_back
    if (event == "call" and caller and caller.f_globals.get("__name__") == "idna.codec"
            and frame.f_globals.get("__name__") == "idna.core"):
        print(caller.f_code.co_firstlineno, caller.f_lineno, frame.f_code.co_firstlineno)
sys.setprofile(record)
codec.Codec().encode("example")
codec.Codec().decode(b"example")
codec.IncrementalEncoder().encode("example", True)
codec.IncrementalDecoder().decode(b"example", True)
sys.setprofile(None)
"""


def runtime(python: Path, root: Path, script: str) -> list[str]:
    return subprocess.check_output(
        [python, "-I", "-S", "-B", "-c", "import sys\nsys.path.insert(0, '.')\n" + script],
        cwd=root,
        text=True,
    ).splitlines()


async def exercise(python: Path, real: Path, root: Path) -> None:
    cases = [c for c in labels() if c.language == "python" and c.kind == "method-owner"]
    observed = runtime(python, real, IDNA)
    assert observed == [
        " ".join((c.caller.split(":")[1], c.sites.split(":")[0], c.target.split(":")[1]))
        for c in cases
    ], observed
    print("CPython idna caller, site and target lines", observed)
    root.mkdir()
    shutil.copy(real / CONFIG, root / CONFIG)
    (root / "client.py").write_text(CLIENT)
    (root / "colors.py").write_text("def blue() -> int: return 1\ndef green() -> int: return 2\n")
    gateway = root / "gateway.py"
    blue = "from colors import blue as run\n"
    green = blue.replace("blue", "green")
    gateway.write_text(blue)
    async with (
        session(python, root, None, False) as plain,
        session(python, root, root, True) as client,
    ):
        terms = ["run", "shadow", "nested", "decorated", "dispatch", "blue", "green"]
        ids = orient_handles(await call(client, None, terms=terms))
        caller = ids["run", "client.py", 5]
        targets = [ids["blue", "colors.py", 1], ids["green", "colors.py", 2]]
        excluded = [
            ids[name, "client.py", line]
            for name, line in (("shadow", 7), ("nested", 9), ("decorated", 13), ("dispatch", 14))
        ]
        pair = [caller, targets[0]]
        generations = set()

        async def check(index: int) -> None:
            output = runtime(
                python,
                root,
                "from client import Client\nc = Client()\nprint(c.run(), c.shadow(lambda: 3))",
            )
            assert output == [f"{index + 1} 3"]
            generation = await route(client, [caller, targets[index]], [6], "Pyright")
            assert generation not in generations
            generations.add(generation)
            negatives = [[caller, targets[1 - index]], [excluded[-1], caller]]
            negatives.extend([owner, target] for owner in excluded for target in targets)
            for keys in negatives:
                reply = json.loads(await call(client, None, symbols=keys, mode="path"))
                assert (
                    reply["status"] == "not-found" and reply["coverage"]["generation"] == generation
                ), reply

        await check(0)
        save(gateway, green)
        await unavailable(client, pair)
        await check(1)
        save(gateway, "from missing import run\n")
        for _ in range(12):
            await unavailable(client, pair)
            await asyncio.sleep(0.1)
        source = json.loads(await call(plain, None, symbols=[caller], focus="source"))
        assert "return run()" in source["symbols"][0]["src"]["text"]
        save(gateway, blue)
        await check(0)
        print("method redirect, exclusions, structural peer and recovery", len(generations))


async def run(cache: Path, python: Path | None = None) -> None:
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        root = base / "fixture"
        shutil.copytree(cache / "cycle32/tools/node_modules/pyright", base / "data/pyright")
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WATCH_EVENTS="1",
        ):
            try:
                await exercise(
                    python or cache / "cycle35/venv/bin/python", cache / "cycle33/real", root
                )
            finally:
                request_watch_stop(root)
                assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    asyncio.run(
        run(
            Path(sys.argv[1]).resolve(), Path(sys.argv[2]).absolute() if len(sys.argv) > 2 else None
        )
    )
