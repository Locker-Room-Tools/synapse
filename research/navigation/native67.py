"""Compare polling policies while the installed server refreshes a Go build."""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from research.navigation import native65, native66
from research.navigation.native24 import call
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native51 import visible
from research.navigation.native63 import fixture
from research.navigation.native65 import pair
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

LIMIT = 6
GATE = """#!/bin/sh
set -eu
if [ "$#" -eq 0 ]; then
    touch waiting
    while [ -f hold ]; do sleep 0.02; done
fi
exec ./go-evidence "$@"
"""


async def replay(python: Path, binary: Path, base: Path, status: str) -> None:
    root = base / "go"
    source = fixture(root)
    fixture(root / "sub/go")
    data = base / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    tools = data / "bin"
    tools.mkdir(parents=True)
    shutil.copy(binary, tools / "go-evidence")
    wrapper = tools / "synapse-go"
    wrapper.write_text(GATE)
    wrapper.chmod(0o700)
    hold, waiting = tools / "hold", tools / "waiting"
    hold.touch()
    try:
        async with session(python, root, root, True) as client:
            local = await pair(client, "probe.go")
            inner = await pair(client, "sub/go/probe.go")
            previous = ""
            for n in (0, 1):
                text = f"Leaf() + {n}"
                if n:
                    hold.touch()
                    save(source, source.read_text().replace("+ 0", "+ 1"))
                await visible(client, local[0], text)
                async with asyncio.timeout(10):
                    while not waiting.exists():
                        await asyncio.sleep(0.02)
                waiting.unlink()
                for attempt in range(1, LIMIT + 1):
                    result = json.loads(
                        await call(client, None, symbols=local, mode="path", focus="source")
                    )
                    if result["status"] == "found":
                        break
                    assert result["status"] in ("unavailable", "stale")
                    assert not {"src", "nodes", "hops"}.intersection(result)
                    assert "outside_build" not in result["coverage"]
                    if attempt == 1:
                        hold.unlink()
                    await asyncio.sleep(0.1)
                assert (
                    attempt > 1
                    and result["status"] == "found"
                    and text in json.dumps(result["src"])
                )
                generation = result["coverage"]["generation"]
                assert generation != previous
                previous = generation

                counts = []
                for aware in (False, True):
                    for count in range(1, LIMIT + 1):
                        page = json.loads(await call(client, None, symbols=inner, mode="path"))
                        coverage = page["coverage"]
                        assert coverage["generation"] == generation and coverage["visited"] == 0
                        assert page["status"] == status and coverage["outside_build"] == [
                            "start",
                            "end",
                        ]
                        if page["status"] not in ("unavailable", "stale") or (
                            aware and coverage.get("outside_build")
                        ):
                            break
                        if count < LIMIT:
                            await asyncio.sleep(0.1)
                    counts.append(count)
                assert counts == [LIMIT if status == "unavailable" else 1, 1]
                print(status, "refresh" if n else "cold", "local", attempt, "excluded", counts)
    finally:
        hold.unlink(missing_ok=True)
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


async def run(cache: Path, control: Path, prototype: Path, candidate: Path) -> None:
    binary = cache / "cycle33/go/go-evidence"
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        await replay(prototype, binary, base / "control", "unavailable")
        await replay(candidate, binary, base / "candidate", "outside-build")
        await native66.run(
            control, candidate, binary, cache / "cycle21/roots/uuid", outside_status="outside-build"
        )
        for trace in (False, True):
            await native65.run(cache, base / f"mixed-{trace}", candidate, trace, membership=True)
            print("mixed workspace controls passed, trace", trace)


if __name__ == "__main__":
    asyncio.run(run(*(Path(arg).absolute() for arg in sys.argv[1:])))
