"""Check source visibility and path withdrawal while each installed worker is blocked."""

import asyncio
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation import native34, native60, native63
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native51 import visible
from research.navigation.native60 import verify_path
from research.navigation.native65 import withheld
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

ENTRY = Path(__file__).with_name("host74.py").resolve()
EXPECTED = {
    "go": "synapse-go",
    "rust": "cargo",
    "csharp": "RoslynProject.dll",
    "typescript": "calls.cjs",
    "python": "langserver.index.js",
}


async def exercise(root: Path, python: Path) -> None:
    family = root.name
    if family in native63.PROVIDERS:
        source = native63.fixture(root)
        caller, target, line, provider = "Start", "Leaf", 3, native63.PROVIDERS[family]
        before = "Leaf() + 0"
    else:
        source, caller, target, line, provider = native60.fixture(root, family == "rust")
        before = target + "()"
    after = target + "() + 74"
    log = root.with_suffix(".jsonl")
    hold = log.with_suffix(".hold")
    with patch.dict(os.environ, REPLAY_LOG=str(log)):
        async with session(python, root, root, True, entry=ENTRY) as client:

            async def handles() -> list[str]:
                ids = orient_handles(await call(client, None, terms=[caller, target]))
                return [
                    next(h for (n, _, _), h in ids.items() if n == name)
                    for name in (caller, target)
                ]

            keys = await handles()
            first = await verify_path(client, keys, line, provider, before)
            log.touch()
            assert await handles() == keys
            assert await verify_path(client, keys, line, provider, before) == first
            assert not log.read_bytes()
            hold.touch()
            try:
                save(source, source.read_text().replace(before, after))
                async with asyncio.timeout(15):
                    while not log.read_text().endswith("\n"):
                        await asyncio.sleep(0.02)
                    main, command = json.loads(log.read_text())
                    assert not main and EXPECTED[family] in command, command
                    await withheld(client, keys)
                    await visible(client, keys[0], after)
                    assert await handles() == keys
                    await withheld(client, keys)
                    assert len(log.read_text().splitlines()) == 1
            finally:
                hold.unlink()
            second = await verify_path(client, keys, line, provider, after)
            assert second != first
            print(
                family,
                "blocked",
                command,
                "source visible, old path withdrawn, fresh path restored",
            )


async def run(build: Path, base: Path) -> None:
    data = base / "data"
    native34.install_tools(build / "cache", data, build / "csharp/out/bin/RoslynProject/release")
    for family in EXPECTED:
        root = base / family
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)):
            try:
                await exercise(root, build / "venv/bin/python")
            finally:
                request_watch_stop(root)
                assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
