"""Exercise offline helper staging and live selection through the installed server."""

import asyncio
import json
import multiprocessing
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.host60 import inventory, selected
from research.navigation.host84 import HELPER, install
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import route, session
from research.navigation.native63 import fixture, probe
from research.navigation.native82 import probe as ordinary
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop


def interrupt(
    root: Path, store: Path, artifact: Path, digest: bytes, host: dict[str, str], copying: bool
) -> None:
    def partial(source: Path, target: Path) -> None:
        target.write_bytes(b"partial")
        os._exit(84)

    def cutover(pending: Path, target: Path) -> None:
        assert target == store / "active" and pending.read_bytes() == b"v2"
        os._exit(85)

    fault = patch("shutil.copyfile", partial) if copying else patch.object(Path, "replace", cutover)
    with fault:
        install(root, store, "v2", artifact, digest, host)


def doctor(python: Path, root: Path, *, trust: bool, verified: bool) -> None:
    env = dict(os.environ)
    if trust:
        env["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
    result = subprocess.check_output(
        [python, "-I", "-m", "synapse", "doctor", "--path", root, "--json"],
        cwd=root.parent,
        env=env,
        timeout=60,
    )
    checks = json.loads(result)["checks"]
    assert all(c["status"] == "ok" for c in checks), checks
    (message,) = [c["message"] for c in checks if c["name"] == "server_instructions"]
    assert "structural navigation" in message and ("verified call paths" in message) == verified
    print("doctor", trust, message)


async def check_uuid(python: Path, root: Path) -> None:
    shutil.copytree(".ai/cycle05/roots/uuid@v1.6.0", root)
    root.chmod(0o700)
    try:
        for trust in (False, True):
            async with session(python, root, root if trust else None, trust) as client:
                ids = orient_handles(await call(client, None, terms=["NewString", "NewRandom"]))
                pair = [ids["NewString", "version4.go", 21], ids["NewRandom", "version4.go", 39]]
                if trust:
                    await route(client, pair)
                page = json.loads(
                    await call(client, None, symbols=pair, mode="path", focus="source")
                )
                scope = page["coverage"]["scope"]
                assert scope == (
                    "verified-backend-calls" if trust else "indexed-exact-scoped-calls"
                )
                assert page["status"] == "found" and [n["h"] for n in page["nodes"]] == pair
                (hop,) = page["hops"]
                assert (hop["file"], hop["line"], hop["column"]) == ("version4.go", 22, 14)
                assert "Must(NewRandom()).String()" in json.dumps(page["src"])
                print("uuid", trust, scope, hop)
            doctor(python, root, trust=trust, verified=trust)
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


async def run(build: Path, base: Path) -> None:
    python = build / "venv/bin/python"
    first, second = build / "artifacts/first", build / "artifacts/second"
    approved = {
        name: bytes.fromhex(value)
        for value, name in (row.split() for row in (build / "approved").read_text().splitlines())
    }
    a, b = approved["first"], approved["second"]
    third = build / "artifacts/third"
    assert len({a, b, approved["third"]}) == 3
    host = json.loads(
        subprocess.check_output(
            ["go", "env", "-json", "GOOS", "GOARCH", "GOVERSION", "GOROOT"], cwd=build
        )
    )
    host["Compiler"] = host.pop("GOVERSION")
    sdk = host.pop("GOROOT")
    root, data = base / "go", base / "data"
    source = fixture(root)
    original = source.read_text()
    store = data / "managed/go"
    pointer = store / "active"
    os.environ.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
    os.environ.update(
        SYNAPSE_DATA_DIR=str(data),
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        REPLAY_OBSERVE_ONLY="1",
        SYNAPSE_SHARED_WATCH="1",
    )
    try:
        keys = await ordinary(python, root, trusted=True)
        doctor(python, root, trust=True, verified=False)
        os.environ["GOROOT"] = sdk
        one = install(root, store, "v1", first, a, host)
        old = inventory(one)
        previous = pointer.stat()
        assert install(root, store, "v1", first, a, host) == one
        assert previous.st_ino == pointer.stat().st_ino
        assert "SYNAPSE_TRUSTED_WORKSPACE" not in os.environ
        assert await ordinary(python, root) == keys
        doctor(python, root, trust=False, verified=False)
        doctor(python, root, trust=True, verified=True)
        async with probe(python, root, "first", one) as check_one:
            await check_one(0)
            with patch.dict(os.environ, GOROOT=str(base / "missing-sdk")):
                try:
                    install(root, store, "v2", second, b, host)
                except ValueError as exc:
                    assert str(exc) == "Cannot load host test module"
                else:
                    raise AssertionError("Published without a usable SDK")
            assert selected(store) == one and not (store / "v2").exists()
            print("rejected missing SDK")
            for copying in (True, False):
                child = multiprocessing.get_context("spawn").Process(
                    target=interrupt, args=(root, store, second, b, host, copying)
                )
                child.start()
                child.join(45)
                if child.is_alive():
                    child.kill()
                    child.join()
                    raise TimeoutError("Update did not reach the interruption point")
                assert child.exitcode == (84 if copying else 85), child.exitcode
                assert selected(store) == one and inventory(one) == old
                assert previous.st_ino == pointer.stat().st_ino
                assert (store / "v2").exists() != copying
                print("interrupted", child.exitcode, "selection", pointer.read_text())
                async with probe(python, root, f"interrupted-{child.exitcode}", one) as restarted:
                    await restarted(0)
            staged = (store / "v2" / HELPER).stat()
            two = install(root, store, "v2", second, b, host)
            assert staged.st_ino == (two / HELPER).stat().st_ino
            new = inventory(two)
            assert new != old and selected(store) == two
            assert await ordinary(python, root) == keys
            doctor(python, root, trust=False, verified=False)
            doctor(python, root, trust=True, verified=True)
            async with probe(python, root, "second", two) as check_two:
                await check_two(0)
                try:
                    install(root, store, "v1", third, approved["third"], host)
                except ValueError as exc:
                    assert str(exc) == "Unexpected helper contents"
                else:
                    raise AssertionError("Replaced a slot still used by the first session")
                assert selected(store) == two and inventory(one) == old
                print("rejected third build while v1 in use")
                save(source, original.replace("+ 0", "+ 1"))
                await asyncio.gather(check_one(1), check_two(1))
                assert install(root, store, "v1", first, a, host) == one
                async with probe(python, root, "rollback", one) as restarted:
                    await restarted(1)
                    save(source, original)
                    await asyncio.gather(check_one(0), check_two(0), restarted(0))
        assert inventory(one) == old and inventory(two) == new and selected(store) == one
        assert await ordinary(python, root) == keys
        doctor(python, root, trust=False, verified=False)
        doctor(python, root, trust=True, verified=True)
        assert await ordinary(python, root, trusted=True, enabled=True) == keys
        await check_uuid(python, base / "uuid")
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory(dir="/tmp") as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
