"""Exercise three immutable Go installations across live installed stdio sessions."""

import asyncio
import multiprocessing
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.host60 import inventory, selected
from research.navigation.host84 import HELPER
from research.navigation.host85 import RECORD
from research.navigation.native25 import save
from research.navigation.native63 import fixture, probe
from research.navigation.native82 import probe as ordinary
from research.navigation.native84 import doctor
from research.navigation.native85 import identity, stage, update
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop


def interrupt(build: Path, root: Path, store: Path, sdk: Path, publish: bool) -> None:
    def stop(source: Path, target: Path) -> None:
        if publish:
            assert target == store / "v3" and (source / RECORD).read_text() == str(sdk)
            os._exit(86)
        assert target == store / "active" and source.read_bytes() == b"v3"
        os._exit(87)

    with patch.object(Path, "rename" if publish else "replace", stop):
        stage(build, root, store, "third", "v3", sdk)


async def run(build: Path, base: Path) -> None:
    python = build / "bound/bin/python"
    legacy = build / "legacy/bin/python"
    sdk, _ = identity(build)
    root, data = base / "go", base / "data"
    source = fixture(root)
    original = source.read_text()
    store = data / "managed/go"
    pointer = store / "active"
    one, two, three = (store / name for name in ("v1", "v2", "v3"))
    os.environ.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
    os.environ.update(
        SYNAPSE_DATA_DIR=str(data),
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_SHARED_WATCH="1",
        REPLAY_OBSERVE_ONLY="1",
        GOROOT=str(base / "absent"),
    )
    try:
        update(build, root, store, "first", "v1", sdk)
        first = inventory(one)
        async with probe(python, root, "first", one) as check_one:
            await check_one(0)
            update(build, root, store, "second", "v2", sdk)
            second = inventory(two)
            assert first != second
            async with probe(python, root, "second", two) as check_two:
                await check_two(0)
                before = pointer.stat().st_ino
                for slot in (one, two):
                    try:
                        stage(build, root, store, "third", slot.name, sdk)
                    except ValueError as exc:
                        assert str(exc) == "Unexpected helper contents"
                    else:
                        raise AssertionError("Overwrote an occupied installation")
                    assert pointer.stat().st_ino == before and inventory(slot) == (
                        first if slot == one else second
                    )
                    print("refused", slot.name)
                for publish in (True, False):
                    child = multiprocessing.get_context("spawn").Process(
                        target=interrupt, args=(build, root, store, sdk, publish)
                    )
                    child.start()
                    child.join(45)
                    if child.is_alive():
                        child.kill()
                        child.join()
                        raise TimeoutError("Update failed to reach publication")
                    assert child.exitcode == (86 if publish else 87), child.exitcode
                    assert pointer.stat().st_ino == before and selected(store) == two
                    assert three.exists() != publish
                    async with probe(python, root, f"interrupted-{child.exitcode}", two) as restart:
                        await restart(0)
                third = inventory(three)
                assert third != first and third != second
                staged = [(three / name).stat().st_ino for name in (HELPER, RECORD)]
                update(build, root, store, "third", "v3", sdk)
                assert selected(store, extended=True) == three and selected(store) is None
                assert staged == [(three / name).stat().st_ino for name in (HELPER, RECORD)]
                doctor(python, root, trust=True, verified=True)
                doctor(python, root, trust=False, verified=False)
                keys = await ordinary(python, root)
                assert await ordinary(legacy, root, trusted=True) == keys
                doctor(legacy, root, trust=True, verified=False)
                async with probe(python, root, "third", three) as check_three:
                    await check_three(0)
                    save(source, original.replace("+ 0", "+ 1"))
                    await asyncio.gather(check_one(1), check_two(1), check_three(1))
                    update(build, root, store, "first", "v1", sdk)
                    assert selected(store) == one
                    doctor(legacy, root, trust=True, verified=True)
                    async with probe(python, root, "rollback", one) as restart:
                        await restart(1)
                        save(source, original)
                        await asyncio.gather(check_one(0), check_two(0), check_three(0), restart(0))
        for folder, expected in ((one, first), (two, second), (three, third)):
            assert inventory(folder) == expected and (folder / RECORD).read_text() == str(sdk)
        assert selected(store) == one
        assert await ordinary(legacy, root, trusted=True, enabled=True) == keys
        print("preserved", one.name, two.name, three.name)
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory(dir="/tmp") as tmp, patch.dict(os.environ):
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
