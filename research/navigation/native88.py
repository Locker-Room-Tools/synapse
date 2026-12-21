"""Exercise offline Rust upgrades with two installed servers sharing one project."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.host60 import inventory, selected
from research.navigation.host88 import install
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native51 import visible
from research.navigation.native60 import fixture, launches, verify_path
from research.navigation.native84 import doctor
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

OBSERVER = Path(__file__).with_name("observe62.py").resolve()
ANALYZER = Path("rust-analyzer")
DECODER = Path("scip/node_modules/@scip-code/scip/dist/scip_pb.js")


@asynccontextmanager
async def probe(
    python: Path, root: Path, label: str, slot: Path | None, *, trace: bool = True
) -> AsyncIterator[Callable[[str], Awaitable[None]]]:
    log = root.parent / (label + ".jsonl")
    trusted = slot is not None
    with patch.dict(os.environ, REPLAY_LOG=str(log)):
        async with session(
            python, root, root if trusted else None, trusted, entry=OBSERVER if trace else None
        ) as client:
            ids = orient_handles(await call(client, None, terms=["run", "choose"]))
            keys = [
                next(h for (name, _, _), h in ids.items() if name == term)
                for term in ("run", "choose")
            ]
            previous = ""

            async def check(text: str) -> None:
                nonlocal previous
                if slot is None:
                    await visible(client, keys[0], text)
                    page = json.loads(await call(client, None, symbols=keys, mode="path"))
                    assert (
                        page["coverage"]["scope"] == "indexed-exact-scoped-calls"
                        and page["status"] == "not-found"
                        and not log.exists()
                    )
                    print("structural", label, page["status"], text)
                    return
                generation = await verify_path(client, keys, 1, "rust-analyzer", text)
                assert previous != generation
                previous = generation
                if trace:
                    launches(log, slot, True)
                print("verified", label, slot.name, generation, text)

            yield check


async def preflight(python: Path, data: Path) -> None:
    root = data.parent / "fixture"
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)):
        fixture(root, True)
        slot = selected(data / "managed/rust")
        assert slot is not None
        try:
            async with probe(python, root, "preflight", slot, trace=False) as check:
                await check("choose()")
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


async def stage(build: Path, root: Path, store: Path, slot: str, artifact: Path) -> Path:
    return await install(
        root,
        store,
        slot,
        artifact,
        inventory(build / "approved"),
        lambda data: preflight(build / "venv/bin/python", data),
    )


async def interrupt(build: Path, root: Path, store: Path, point: str) -> None:
    replace = Path.replace
    rename = Path.rename

    def before_rename(source: Path, target: Path) -> Path:
        if target == store / "v2":
            assert (source / DECODER).is_file()
            os._exit(88)
        return rename(source, target)

    def before_switch(source: Path, target: Path) -> Path:
        if target == store / "active":
            assert source.read_bytes() == b"v2"
            os._exit(89)
        return replace(source, target)

    with patch.object(
        Path,
        "rename" if point == "publish" else "replace",
        before_rename if point == "publish" else before_switch,
    ):
        await stage(build, root, store, "v2", build / "artifact")


async def run(build: Path, base: Path) -> None:
    python = build / "venv/bin/python"
    artifact = build / "artifact"
    expected = inventory(build / "approved")
    assert len(expected) == 372 and ANALYZER in expected and DECODER in expected
    root, data = base / "rust", base / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    store = data / "managed/rust"
    pointer = store / "active"
    source, *_ = fixture(root, True)
    original = source.read_text()

    def edit(n: int) -> str:
        text = f"choose() + {n}"
        save(source, original.replace("choose()", text))
        return text

    try:
        one = await stage(build, root, store, "v1", artifact)
        two = store / "v2"
        before = pointer.stat().st_ino
        assert selected(store) == one
        doctor(python, root, trust=True, verified=True)
        doctor(python, root, trust=False, verified=False)
        async with (
            probe(python, root, "original", one) as first,
            probe(python, root, "untrusted", None) as structural,
        ):
            await first("choose()")
            await structural("choose()")
            bad = base / "incomplete"
            shutil.copytree(artifact, bad)
            (bad / DECODER).unlink()
            for item in (DECODER, ANALYZER):
                if item == ANALYZER:
                    shutil.copy2(artifact / DECODER, bad / DECODER)
                    with (bad / ANALYZER).open("ab") as stream:
                        stream.write(b"changed")
                try:
                    await stage(build, root, store, "v2", bad)
                except ValueError as exc:
                    assert str(exc) == "Unexpected tool inventory"
                else:
                    raise AssertionError("Invalid artifact accepted")
                assert (
                    not two.exists() and pointer.stat().st_ino == before and selected(store) == one
                )
                print("rejected", item)
            for point, code in (("publish", 88), ("switch", 89)):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-u",
                        "-m",
                        "research.navigation.native88",
                        point,
                        build,
                        root,
                        store,
                    ],
                    timeout=120,
                )
                assert result.returncode == code
                assert pointer.stat().st_ino == before and selected(store) == one
                assert two.exists() == (point == "switch") and inventory(one) == expected
                async with probe(python, root, point, one) as restart:
                    await restart("choose()")
            staged = [(two / p).stat().st_ino for p in (ANALYZER, DECODER)]
            assert await stage(build, root, store, "v2", artifact) == two
            assert selected(store) == two and staged == [
                (two / p).stat().st_ino for p in (ANALYZER, DECODER)
            ]
            doctor(python, root, trust=True, verified=True)
            async with probe(python, root, "updated", two) as second:
                await second("choose()")
                text = edit(1)
                await asyncio.gather(first(text), second(text), structural(text))
                assert await stage(build, root, store, "v1", artifact) == one
                assert selected(store) == one
                async with probe(python, root, "rollback", one) as restart:
                    await restart(text)
                    text = edit(2)
                    await asyncio.gather(first(text), second(text), restart(text), structural(text))
        assert inventory(one) == inventory(two) == inventory(artifact) == expected
        doctor(python, root, trust=True, verified=True)
        doctor(python, root, trust=False, verified=False)
        async with probe(python, root, "fresh", one, trace=False) as fresh:
            await fresh(text)
        async with probe(python, root, "untrusted-fresh", None) as public:
            await public(text)
        print("preserved", len(expected), "files per slot")
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run the replay with assertions enabled")
    os.environ.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
    if sys.argv[1] in ("publish", "switch"):
        asyncio.run(interrupt(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[1]))
    else:
        with TemporaryDirectory(dir="/tmp") as tmp:
            asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
