"""Exercise independent family updates against a single offline host store."""

import asyncio
import os
import shutil
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from research.navigation.host60 import activate, inventory, selected
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native51 import visible
from research.navigation.native60 import fixture, launches, verify_path
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

ENTRY = Path(__file__).with_name("host61.py").resolve()


async def run(cache: Path, base: Path, python: Path, entry: Path | None) -> None:
    data = base / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    rust, ts = base / "rust", base / "typescript"
    projects = {root: fixture(root, root == rust) for root in (rust, ts)}
    original = {root: info[0].read_text() for root, info in projects.items()}
    keys: dict[Path, list[str]] = {}
    text = {root: info[2] + "()" for root, info in projects.items()}

    def edit(n: int) -> None:
        for root, (source, _, target, _, _) in projects.items():
            text[root] = f"{target}() + {n}"
            save(source, original[root].replace(target + "()", text[root]))

    @asynccontextmanager
    async def probe(
        root: Path, label: str, slot: Path | None, *, trusted: bool = True
    ) -> AsyncIterator[Callable[[], Awaitable[None]]]:
        _, caller, target, line, provider = projects[root]
        trace = base / f"{root.name}-{label}"
        os.environ["REPLAY_LOG"] = str(trace)
        grant = root if trusted else None
        async with session(python, root, grant, slot is not None, entry=entry) as client:
            ids = orient_handles(await call(client, None, terms=[caller, target]))
            handles = [
                next(h for (name, _, _), h in ids.items() if name == n) for n in (caller, target)
            ]
            assert handles == keys.setdefault(root, handles)
            previous = ""

            async def check() -> None:
                nonlocal previous
                if slot is None:
                    await visible(client, handles[0], text[root])
                    assert not trace.exists()
                    print(provider, label, "structural", text[root])
                    return
                generation = await verify_path(client, handles, line, provider, text[root])
                assert generation != previous
                previous = generation
                if entry is not None:
                    launches(trace, slot, root == rust, fixed=slot == data)
                print(
                    provider,
                    label,
                    slot.relative_to(data) if slot != data else "fixed",
                    generation,
                    text[root],
                )

            await check()
            yield check

    try:
        async with probe(rust, "missing", None), probe(ts, "missing", None):
            pass
        (data / "bin").mkdir()
        shutil.copy(cache / "cycle09/bin/rust-analyzer", data / "bin")
        shutil.copytree(cache / "cycle09/batch/node_modules", data / "scip/node_modules")
        compiler = data / "typescript/node_modules/typescript"
        shutil.copytree(cache / "cycle31/tools/node_modules/typescript", compiler)
        shutil.copy("backends/typescript/calls.cjs", data / "typescript")
        async with probe(rust, "fixed", data), probe(ts, "fixed", data):
            pass

        r, t = data / "managed/rust", data / "managed/typescript"
        r1, r2, t1, t2 = r / "v1", r / "v2", t / "v1", t / "v2"
        shutil.copytree(data / "bin", r1)
        shutil.copytree(data / "scip", r1 / "scip")
        shutil.copytree(compiler, t1 / "typescript")
        shutil.copy(data / "typescript/calls.cjs", t1 / "typescript")
        ra, tc = inventory(r1), inventory(t1)
        print("files", len(ra), len(tc))
        meta = t1 / "typescript/package.json"
        meta.write_text('{"name":"typescript","version":"0.0.0"}')
        assert not activate(t1, tc) and activate(r1, ra)
        assert selected(r) == r1 and selected(t) is None
        async with probe(rust, "first", r1) as old_r:
            async with probe(ts, "rejected", data):
                pass
            shutil.copy(compiler / "package.json", meta)
            r2.mkdir()
            shutil.copy(r1 / "rust-analyzer", r2)
            assert not activate(r2, ra) and activate(t1, tc)
            assert selected(r) == r1 and selected(t) == t1
            async with probe(ts, "first", t1) as old_t:
                edit(1)
                await asyncio.gather(old_r(), old_t())
                shutil.copytree(r1 / "scip", r2 / "scip")
                shutil.copytree(t1, t2)
                assert activate(r2, ra) and selected(t) == t1
                async with probe(rust, "second", r2) as new_r:
                    assert activate(t2, tc) and selected(r) == r2
                    async with probe(ts, "second", t2) as new_t:
                        edit(2)
                        await asyncio.gather(old_r(), old_t(), new_r(), new_t())
                        assert activate(r1, ra) and selected(t) == t2
                        async with probe(rust, "rollback", r1), probe(ts, "retained", t2):
                            pass
                        assert activate(t1, tc) and selected(r) == r1
                        async with probe(ts, "rollback", t1):
                            pass
                        edit(3)
                        await asyncio.gather(old_r(), old_t(), new_r(), new_t())
        assert inventory(r1) == inventory(r2) == ra
        assert inventory(t1) == inventory(t2) == tc
        for root, slot, expected, peer, peer_slot in (
            (rust, r1, ra, ts, t1),
            (ts, t1, tc, rust, r1),
        ):
            async with probe(root, "untrusted", None, trusted=False):
                pass
            save(slot.parent / "active", "../v1")
            async with probe(root, "invalid", None), probe(peer, "unaffected", peer_slot):
                pass
            assert activate(slot, expected)
        print("independent rollback and structural controls OK")
    finally:
        for root in projects:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    cache = Path(sys.argv[1]).resolve()
    python = (
        Path(sys.argv[2]).absolute() if len(sys.argv) > 2 else cache / "cycle57/venv/bin/python"
    )
    launcher = ENTRY if len(sys.argv) == 2 else None
    if len(sys.argv) > 3:
        launcher = Path(sys.argv[3]).resolve()
    with TemporaryDirectory() as tmp:
        asyncio.run(run(cache, Path(tmp).resolve(), python, launcher))
