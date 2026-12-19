"""Exercise the installed stdio server on a real Rust crate and a local dependency."""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from mcp import ClientSession

from research.navigation import native23
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import group_exists, save
from research.navigation.native26 import session
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_root, db_file_path


async def route(
    client: ClientSession, keys: list[str], lines: list[int], provider: str = "rust-analyzer"
) -> str:
    async with asyncio.timeout(60):
        while True:
            path = json.loads(
                await call(client, None, symbols=[keys[0], keys[-1]], mode="path", focus="source")
            )
            coverage = path["coverage"]
            assert coverage["scope"] == "verified-backend-calls"
            if path["status"] not in ("unavailable", "stale"):
                break
            assert not {"src", "nodes", "hops"}.intersection(path)
            await asyncio.sleep(0.1)
    assert path["status"] == "found" and path["src"], path
    assert [n["h"] for n in path["nodes"]] == keys
    assert coverage["provider"] == provider
    assert [h["line"] for h in path["hops"]] == lines
    assert all(h["res"] == "backend" for h in path["hops"])
    return str(coverage["generation"])


async def unavailable(client: ClientSession, keys: list[str]) -> None:
    result = json.loads(await call(client, None, symbols=keys, mode="path"))
    assert result["status"] == "unavailable" and not {"src", "nodes", "hops"}.intersection(
        result
    ), result


async def exercise(python: Path, binary: Path, decoder: Path, crate: Path, base: Path) -> None:
    real = base / "matchit"
    shutil.copytree(crate, real)
    root = base / "workspace"
    native23.setup(root)
    os.environ["CARGO_TARGET_DIR"] = str(root / "target")
    analyzer = data_root() / "bin/rust-analyzer"
    analyzer.parent.mkdir(parents=True)
    modules = data_root() / "scip/node_modules"
    shutil.copytree(decoder / "node_modules", modules)
    try:
        async with session(python, root, root, False):
            pass
        analyzer.write_text("#!/bin/sh\necho 'rust-analyzer incompatible'\n")
        analyzer.chmod(0o700)
        async with session(python, root, root, False):
            pass
        shutil.copy(binary, analyzer)
        package = modules / "@scip-code/scip/package.json"
        package.rename(package.with_suffix(".missing"))
        async with session(python, root, root, False):
            pass
        package.with_suffix(".missing").rename(package)
        print("missing or incompatible tool and absent decoder structural")
        assert not db_file_path(real).exists()
        async with session(python, real, real, True) as cold:
            data = orient_handles(
                await call(cold, None, terms=["normalize_params", "find_wildcard"])
            )
            pair = [
                data["normalize_params", "src/tree.rs", 666],
                data["find_wildcard", "src/tree.rs", 752],
            ]
            await route(cold, pair, [681])
            print("cold matchit normalize_params -> find_wildcard")
        async with session(python, root, None, False) as plain:
            terms = ["run", "choose", "value"]
            page = await call(plain, None, terms=terms)
            handles = orient_handles(page)
            via = [handles["run", native23.CLIENT, 1], handles["choose", native23.ENGINE, 5]]
            slow = [*via, handles["value", "engine/src/slow.rs", 1]]
            fast = [*via, handles["value", "engine/src/fast.rs", 1]]
            baseline = await call(plain, None, symbols=via, mode="path")
            assert json.loads(baseline)["coverage"]["scope"] == "indexed-exact-scoped-calls"
            async with session(python, root, root, True) as active:
                assert (await active.list_tools()).tools == (await plain.list_tools()).tools
                assert await call(active, None, terms=terms) == page
                initial = await route(active, slow, [1, 9])
                print("default dependency verified")
                manifest = root / "client/Cargo.toml"
                original = manifest.read_text()
                enabled = original + 'default = ["accelerate"]\n'
                save(manifest, enabled)
                await unavailable(active, via)
                selected = await route(active, fast, [1, 7])
                miss = json.loads(await call(active, None, symbols=slow[::2], mode="path"))
                assert miss["status"] == "not-found", miss
                print("manifest-only switch verified")
                dep = root / "engine/src/fast.rs"
                start = monotonic()
                save(dep, dep.read_text().replace("22", "33"))
                while "33 }" not in await call(plain, None, symbols=[fast[-1]], focus="source"):
                    await asyncio.sleep(0.025)
                ms = round(1000 * (monotonic() - start), 1)
                edited = await route(active, fast, [1, 7])
                print("source and path ms", ms, round(1000 * (monotonic() - start), 1))
                lock = root / "Cargo.lock"
                locked = lock.read_text()
                save(lock, "invalid lock\n")
                for _ in range(8):
                    await unavailable(active, via)
                    await asyncio.sleep(0.1)
                save(lock, locked)
                restored = await route(active, fast, [1, 7])
                save(manifest, enabled.replace('["accelerate"]', '["nonexistent"]'))
                for _ in range(8):
                    await unavailable(active, via)
                    await asyncio.sleep(0.1)
                save(manifest, original)
                recovered = await route(active, slow, [1, 9])
                assert len({initial, selected, edited, restored, recovered}) == 5
                assert lock.read_text() == locked
                print("invalid lock and invalid feature withdrawn and recovered")
            assert await call(plain, None, symbols=via, mode="path") == baseline
            analyzer.write_text(
                '#!/bin/sh\nbin=$(dirname "$0")\n'
                'case "$1" in\n'
                '--version) echo "rust-analyzer fixture"; exit 0;;\n'
                '--help) echo "rust-analyzer scip --config-path"; exit 0;;\n'
                "scip) ;;\n*) exit 1;;\nesac\n"
                'echo "$$" > "$bin/pid"\nexec /bin/sleep 120\n'
            )
            analyzer.chmod(0o700)
            async with session(python, root, root, True) as stalled:
                marker = analyzer.with_name("pid")
                async with asyncio.timeout(10):
                    while not marker.exists() or not marker.read_text().strip():
                        await asyncio.sleep(0.02)
                pid = int(marker.read_text())
                assert group_exists(pid)
                await unavailable(stalled, via)
                save(lock, locked + "\n")
                async with asyncio.timeout(10):
                    while not marker.read_text().strip() or int(marker.read_text()) == pid:
                        await asyncio.sleep(0.02)
                assert not group_exists(pid)
                pid = int(marker.read_text())
                assert group_exists(pid)
                await unavailable(stalled, via)
            assert not group_exists(pid)
            shutil.copy(binary, analyzer)
            assert await call(plain, None, symbols=via, mode="path") == baseline
            async with session(python, root, root, True) as fresh:
                assert await route(fresh, slow, [1, 9]) != recovered
            print("blocked exports cancelled on edit and EOF, peer and restart verified")
        assert not any((project / "target").exists() for project in (root, real))
    finally:
        for folder in (root, real):
            request_watch_stop(folder)
            assert wait_for_watch_to_stop(folder)


async def run() -> None:
    paths = [Path(arg).absolute() for arg in sys.argv[1:]]
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WATCH_EVENTS="1",
        ):
            async with asyncio.timeout(200):
                python, analyzer, decoder, crate = paths
                await exercise(python, analyzer, decoder, crate, base)


if __name__ == "__main__":
    asyncio.run(run())
