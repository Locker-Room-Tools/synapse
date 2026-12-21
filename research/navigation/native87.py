"""Replay both Go upgrade orders against the same installed readers and host state."""

import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.host60 import inventory, selected
from research.navigation.host84 import HELPER
from research.navigation.host85 import RECORD
from research.navigation.native25 import save
from research.navigation.native63 import fixture
from research.navigation.native63 import probe as observe
from research.navigation.native82 import probe
from research.navigation.native84 import doctor
from research.navigation.native85 import identity, paths, stage, update
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop


def interrupt(build: Path, root: Path, store: Path) -> None:
    def stop(source: Path, target: Path) -> None:
        assert target == store / "active" and source.read_bytes() == b"v2"
        os._exit(87)

    sdk, _ = identity(build)
    with patch.object(Path, "replace", stop):
        stage(build, root, store, "second", "v2", sdk)


async def check(python: Path, root: Path, expected: str) -> None:
    assert expected in ("verified", "structural", "gap")
    doctor(python, root, trust=False, verified=False)
    keys = await probe(python, root)
    doctor(python, root, trust=True, verified=expected != "structural")
    if expected == "gap":
        await paths(python, root, gap=True)
    else:
        source = root / "probe.go"
        original = source.read_text()
        assert await probe(python, root, trusted=True, enabled=expected == "verified") == keys
        if expected == "verified":
            save(source, original)


def prepare(build: Path, base: Path, layout: str) -> tuple[Path, Path, Path]:
    root, data = base / "go", base / "data"
    source = fixture(root)
    store = data / "managed/go"
    os.environ.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
    os.environ.pop("GOROOT", None)
    os.environ.update(
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1", SYNAPSE_SHARED_WATCH="1", SYNAPSE_DATA_DIR=str(data)
    )
    if layout == "fixed":
        previous = data / "bin"
        previous.mkdir(parents=True)
        shutil.copy(build / "artifacts/first", previous / HELPER)
    else:
        update(build, root, store, "first", "v1")
        previous = store / "v1"
    return source, store, previous


async def run(build: Path, base: Path, layout: str, ambient: str) -> None:
    assert layout in ("fixed", "v1") and ambient in ("unset", "stale")
    sdk, _ = identity(build)
    source, store, previous = prepare(build, base, layout)
    root = source.parent
    pointer = store / "active"
    if ambient == "stale":
        os.environ["GOROOT"] = str(base / "absent")
    current = build / "current-server/bin/python"
    candidate = build / "bound/bin/python"
    original = "gap" if ambient == "stale" else "verified"
    initial = original if layout == "fixed" else "structural"

    async def compare(label: str, old: str, new: str) -> None:
        for reader, python, result in (("current", current, old), ("candidate", candidate, new)):
            print("start", layout, ambient, label, reader, result)
            await check(python, root, result)
            print("passed", layout, ambient, label, reader, result)

    before = inventory(previous)
    inode = (previous / HELPER).stat().st_ino
    assert set(before) == {HELPER}
    try:
        await compare("before", original, initial)
        old_pointer = pointer.stat().st_ino if pointer.exists() else None
        child = subprocess.run(
            [sys.executable, "-m", "research.navigation.native87", "interrupt", build, root, store],
            timeout=60,
        )
        assert child.returncode == 87
        assert (pointer.stat().st_ino if pointer.exists() else None) == old_pointer
        assert selected(store) == (previous if layout == "v1" else None)
        staged = store / "v2"
        files = [(staged / name).stat().st_ino for name in (HELPER, RECORD)]
        await compare("interrupted", original, initial)
        update(build, root, store, "second", "v2", sdk)
        assert selected(store) == staged
        assert files == [(staged / name).stat().st_ino for name in (HELPER, RECORD)]
        second = inventory(staged)
        await compare("v2", "gap", "verified")
        with patch.dict(os.environ, GOROOT=str(sdk)):
            await check(current, root, "verified")
            print("passed", layout, ambient, "scoped-v2", "current", "verified")
        update(build, root, store, "third", "v3", sdk)
        assert selected(store, extended=True) == store / "v3"
        await compare("v3", "structural", "verified")
        update(build, root, store, "second", "v2", sdk)
        assert selected(store) == staged and inventory(staged) == second
        await compare("back-v2", "gap", "verified")
        if layout == "v1":
            update(build, root, store, "first", "v1")
            assert selected(store) == previous
        else:
            assert pointer.read_bytes() == b"v2"
            pointer.unlink()
        await compare("restored", original, initial)
        assert inventory(previous) == before and (previous / HELPER).stat().st_ino == inode
        assert inventory(staged) == second
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)

    # Keep the second build intact. Use a separate store for the local v2 control.
    other = base / "control"
    os.environ["SYNAPSE_DATA_DIR"] = str(other)
    if layout == "v1":
        shutil.copytree(previous, other / "managed/go/v1")
        (other / "managed/go/active").write_bytes(b"v1")
    else:
        shutil.copytree(previous, other / "bin")
    try:
        update(build, root, other / "managed/go", "bridge", "v2", sdk)
        await compare("local-v2", original, "verified")
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


async def live(build: Path, base: Path, layout: str) -> None:
    sdk, _ = identity(build)
    source, store, previous = prepare(build, base, layout)
    root = source.parent
    os.environ["REPLAY_OBSERVE_ONLY"] = "1"
    candidate = build / "bound/bin/python"
    if layout == "fixed":
        reader, artifact = candidate, "second"
    else:
        reader, artifact = build / "current-server/bin/python", "bridge"
    try:
        async with observe(reader, root, "before", previous) as old:
            await old(0)
            update(build, root, store, artifact, "v2", sdk)
            async with observe(candidate, root, "after", store / "v2") as new:
                await new(0)
                save(source, source.read_text().replace("+ 0", "+ 1"))
                await asyncio.gather(old(1), new(1))
                print("live", layout, artifact)
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    if sys.argv[1] == "interrupt":
        interrupt(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
    elif sys.argv[2] == "live":
        for layout in ("fixed", "v1"):
            with TemporaryDirectory(dir="/tmp") as tmp, patch.dict(os.environ):
                asyncio.run(live(Path(sys.argv[1]).resolve(), Path(tmp).resolve(), layout))
    else:
        with TemporaryDirectory(dir="/tmp") as tmp, patch.dict(os.environ):
            asyncio.run(
                run(Path(sys.argv[1]).resolve(), Path(tmp).resolve(), sys.argv[2], sys.argv[3])
            )
