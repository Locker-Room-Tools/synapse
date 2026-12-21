"""Exercise independent TypeScript and Pyright updates on one offline Node host."""

import asyncio
import os
import shutil
import subprocess
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation import native63
from research.navigation.host60 import inventory, selected
from research.navigation.host88 import install
from research.navigation.native25 import save
from research.navigation.native60 import fixture as ts_fixture
from research.navigation.native63 import probe
from research.navigation.native84 import doctor
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

TS, PY = "typescript", "python"
MISSING = {TS: "typescript/lib/typescript.js", PY: "dist/pyright-langserver.js"}


def fixture(root: Path) -> Path:
    if root.name == PY:
        return native63.fixture(root)
    if root.name == "csharp":
        source = native63.fixture(root)
        source.write_text(
            "using static Engine;\npublic class Probe {\n"
            " public static int Start() => Leaf() + 0;\n}\n"
        )
        (root / "Engine.cs").write_text(
            "public static class Engine { public static int Leaf() => 11; }\n"
        )
        return source
    source, *_ = ts_fixture(root, False)
    source.write_text(source.read_text().replace("blue()", "blue() + 0"))
    return source


def stop(root: Path) -> None:
    request_watch_stop(root)
    assert wait_for_watch_to_stop(root)


async def preflight(python: Path, data: Path, family: str) -> None:
    root = data.parent / family
    slot = selected(data / "managed" / family)
    assert slot
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)), patch.object(native63, "ENTRY", None):
        fixture(root)
        try:
            async with probe(python, root, "preflight", slot) as check:
                await check(0)
        finally:
            stop(root)


async def stage(
    build: Path, root: Path, store: Path, name: str, artifact: Path | None = None
) -> Path:
    family = root.name
    assert family == store.name
    return await install(
        root,
        store,
        name,
        artifact or build / "artifact" / family,
        inventory(build / "approved" / family),
        lambda data: preflight(build / "venv/bin/python", data, family),
    )


async def interrupt(build: Path, root: Path, store: Path) -> None:
    replace = Path.replace

    def before_switch(source: Path, target: Path) -> Path:
        if target == store / "active":
            assert source.read_bytes() == b"v2"
            os._exit(89)
        return replace(source, target)

    with patch.object(Path, "replace", before_switch):
        await stage(build, root, store, "v2")


async def run(build: Path, base: Path) -> None:
    python = build / "venv/bin/python"
    data = base / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    stores = {f: data / "managed" / f for f in MISSING}
    roots = {f: base / f for f in stores}
    sources = {f: fixture(root) for f, root in roots.items()}
    original = {f: source.read_text() for f, source in sources.items()}

    def state() -> dict[str, tuple[Path | None, int]]:
        return {
            f: (selected(store), (store / "active").stat().st_ino) for f, store in stores.items()
        }

    try:
        for f, store in stores.items():
            await stage(build, roots[f], store, "v1")
            assert selected(store) == store / "v1"
            doctor(python, roots[f], trust=True, verified=True)
            doctor(python, roots[f], trust=False, verified=False)

        async with AsyncExitStack() as stack:
            checks = []

            async def open_current(family: str, label: str, n: int) -> None:
                slot = selected(stores[family])
                assert slot
                check = await stack.enter_async_context(probe(python, roots[family], label, slot))
                await check(n)
                checks.append(check)

            async def edit(n: int) -> None:
                for f, source in sources.items():
                    save(source, original[f].replace("() + 0", f"() + {n}"))
                await asyncio.gather(*(check(n) for check in checks))
                print("edit", n, len(checks))

            for f in stores:
                await open_current(f, "original", 0)
                checks.append(
                    await stack.enter_async_context(
                        probe(python, roots[f], "untrusted", None, trusted=False)
                    )
                )

            for n, (f, missing) in enumerate(MISSING.items(), start=1):
                before = state()
                partial = base / ("partial-" + f)
                shutil.copytree(build / "artifact" / f, partial)
                (partial / missing).unlink()
                try:
                    await stage(build, roots[f], stores[f], "v2", partial)
                except ValueError as exc:
                    assert str(exc) == "Unexpected tool inventory"
                else:
                    raise AssertionError("Published a partial tool")
                assert state() == before and not (stores[f] / "v2").exists()
                print("rejected", missing)
                other = PY if f == TS else TS
                result = subprocess.run(
                    [
                        sys.executable,
                        "-u",
                        "-m",
                        "research.navigation.native89",
                        "interrupt",
                        build,
                        roots[f],
                        stores[f],
                    ],
                    timeout=120,
                )
                assert result.returncode == 89
                assert state() == before
                pending = stores[f] / "v2" / missing
                inode = pending.stat().st_ino
                async with probe(python, roots[other], "interrupted", before[other][0]) as peer:
                    await peer(n - 1)
                await edit(n)
                await stage(build, roots[f], stores[f], "v2")
                assert selected(stores[f]) == stores[f] / "v2" and state()[other] == before[other]
                assert pending.stat().st_ino == inode
                await open_current(f, "updated", n)
                doctor(python, roots[f], trust=True, verified=True)
            await edit(3)
            for f in stores:
                other = PY if f == TS else TS
                before = state()
                await stage(build, roots[f], stores[f], "v1")
                assert selected(stores[f]) == stores[f] / "v1" and state()[other] == before[other]
                await open_current(f, "rollback", 3)
                if f == TS:
                    async with probe(python, roots[PY], "independent", stores[PY] / "v2") as peer:
                        await peer(3)
            await edit(4)
        for f, store in stores.items():
            doctor(python, roots[f], trust=True, verified=True)
            doctor(python, roots[f], trust=False, verified=False)
            with patch.object(native63, "ENTRY", None):
                async with probe(python, roots[f], "fresh", store / "v1") as fresh:
                    await fresh(4)
            expected = inventory(build / "approved" / f)
            assert (
                inventory(store / "v1")
                == inventory(store / "v2")
                == inventory(build / "artifact" / f)
                == expected
            )
            print("preserved", f, len(expected))
    finally:
        for root in roots.values():
            stop(root)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run the replay with assertions enabled")
    os.environ.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
    os.environ["REPLAY_OBSERVE_ONLY"] = "1"
    if sys.argv[1] == "interrupt":
        asyncio.run(interrupt(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])))
    else:
        with TemporaryDirectory(dir="/tmp") as tmp:
            asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
