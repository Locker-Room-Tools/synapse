"""Exercise Go SDK selection with separate setup and installed stdio processes."""

import asyncio
import json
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
from research.navigation.native26 import session
from research.navigation.native51 import visible
from research.navigation.native60 import verify_path
from research.navigation.native63 import fixture
from research.navigation.native82 import probe as ordinary
from research.navigation.native84 import check_uuid, doctor
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop


def identity(build: Path) -> tuple[Path, dict[str, str]]:
    sdk = Path((build / "sdk").read_text().strip())
    host = json.loads(
        subprocess.check_output(
            [sdk / "bin/go", "env", "-json", "GOHOSTOS", "GOHOSTARCH", "GOVERSION"],
            cwd=build,
            env=dict(os.environ, GOROOT=str(sdk), GOENV="off", GOTOOLCHAIN="local"),
        )
    )
    return sdk, dict(GOOS=host["GOHOSTOS"], GOARCH=host["GOHOSTARCH"], Compiler=host["GOVERSION"])


def stage(
    build: Path, root: Path, store: Path, artifact: str, slot: str, binding: Path | None = None
) -> None:
    sdk, host = identity(build)
    approved = {
        name: bytes.fromhex(value)
        for value, name in (row.split() for row in (build / "approved").read_text().splitlines())
    }
    with patch.dict(os.environ, {} if binding else dict(GOROOT=str(sdk))):
        install(
            root, store, slot, build / "artifacts" / artifact, approved[artifact], host, sdk=binding
        )


def update(
    build: Path, root: Path, store: Path, artifact: str, slot: str, binding: Path | None = None
) -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "research.navigation.native85",
            "stage",
            build,
            root,
            store,
            artifact,
            slot,
            *([binding] if binding else []),
        ],
        stderr=subprocess.PIPE,
        check=True,
        timeout=60,
    )


async def paths(python: Path, root: Path, *, gap: bool) -> None:
    async with session(python, root, root, True) as client:
        ids = orient_handles(await call(client, None, terms=["Start", "Leaf"]))
        keys = [ids["Start", "probe.go", 3], ids["Leaf", "probe.go", 2]]
        if gap:
            await visible(client, keys[0], "Leaf() + 0")
            for _ in range(6):
                page = json.loads(
                    await call(client, None, symbols=keys, mode="path", focus="source")
                )
                assert page["status"] == "unavailable" and "generation" not in page["coverage"]
                assert not {"src", "nodes", "hops"}.intersection(page)
                await asyncio.sleep(0.2)
        else:
            await verify_path(client, keys, 3, "go/packages", "Leaf() + 0")


async def baseline(build: Path, base: Path) -> None:
    sdk, host = identity(build)
    for artifact in ("first", "third"):
        data = base / artifact
        store = data / "managed/go"
        root = data.parent / (artifact + "-module") / "go"
        fixture(root)
        os.environ["SYNAPSE_DATA_DIR"] = str(data)
        update(build, root, store, artifact, "v1")
        try:
            for label, goroot in (("unset", None), ("correct", sdk), ("stale", base / "absent")):
                with patch.dict(os.environ):
                    os.environ.pop("GOROOT", None)
                    if goroot:
                        os.environ["GOROOT"] = str(goroot)
                    request = json.dumps({"Root": str(root), "Build": {**host, "Tags": []}})
                    directory = store / "v1"
                    report = json.loads(
                        subprocess.check_output(
                            [directory / HELPER, "--describe"],
                            input=request.encode(),
                            cwd=directory,
                            timeout=30,
                        )
                    )
                    gap = "Gap" in report
                    print("control", artifact, label, report.get("Gap", "selected"))
                    assert gap == (label == "stale" or (artifact == "first" and label == "unset"))
                    doctor(build / "venv/bin/python", root, trust=True, verified=True)
                    await paths(build / "venv/bin/python", root, gap=gap)
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


async def candidate(build: Path, base: Path) -> None:
    python = build / "bound/bin/python"
    sdk, host = identity(build)
    root, data = base / "go", base / "data"
    source = fixture(root)
    original = source.read_text()
    store = data / "managed/go"
    pointer = store / "active"
    missing = base / "absent"
    partial = base / "partial"
    (partial / "bin").mkdir(parents=True)
    shutil.copy(sdk / "bin/go", partial / "bin/go")
    wrong = base / "incompatible"
    stub = wrong / "bin/go"
    stub.parent.mkdir(parents=True)
    identity_stub = json.dumps(
        dict(GOHOSTOS=host["GOOS"], GOHOSTARCH=host["GOARCH"], GOVERSION="go0.0.0")
    )
    stub.write_text(f"#!/bin/sh\necho '{identity_stub}'\n")
    stub.chmod(0o700)
    trap = root / "bin/go"
    trap.parent.mkdir()
    ran = root / "ran"
    trap.write_text(f'#!/bin/sh\ntouch "{ran}"\nexit 1\n')
    trap.chmod(0o700)
    os.environ.update(
        SYNAPSE_DATA_DIR=str(data),
        GOROOT=str(missing),
        PATH=str(trap.parent) + os.pathsep + os.environ["PATH"],
    )
    update(build, root, store, "first", "v1", sdk)
    active = store / "v1"
    before = pointer.stat().st_ino, inventory(active)
    for invalid, reason in (
        (missing, b"FileNotFoundError"),
        (wrong, b"Go SDK and helper disagree"),
        (partial, b"FileNotFoundError"),
        (root, b"Expected external Go SDK"),
    ):
        try:
            update(build, root, store, "second", "v2", invalid)
        except subprocess.CalledProcessError as error:
            assert reason in error.stderr, error.stderr
        else:
            raise AssertionError("Invalid SDK accepted")
        assert selected(store) == active and before == (pointer.stat().st_ino, inventory(active))
        assert not (store / "v2").exists()
        print("rejected", invalid.name)
    try:
        await ordinary(python, root)
        doctor(python, root, trust=False, verified=False)
        for label, goroot in (("unset", None), ("correct", sdk), ("stale", missing)):
            os.environ.pop("GOROOT", None)
            if goroot:
                os.environ["GOROOT"] = str(goroot)
            doctor(python, root, trust=True, verified=True)
            await ordinary(python, root, trusted=True, enabled=True)
            save(source, original)
            print("candidate", label, "edit recovered")
        update(build, root, store, "second", "v2", sdk)
        assert selected(store) == store / "v2" and inventory(active) == before[1]
        await ordinary(python, root, trusted=True, enabled=True)
        save(source, original)
        print("updated", "v2")
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    await check_uuid(python, base / "uuid")
    for label, bad in (
        ("legacy", None),
        ("missing", missing),
        ("incompatible", wrong),
        ("incomplete", partial),
        ("workspace", root),
    ):
        other = base / label
        bundle = other / "managed/go"
        shutil.copytree(store, bundle)
        record = bundle / "v2/goroot"
        record.unlink()
        if bad:
            record.write_text(str(bad))
            record.chmod(0o400)
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(other), GOROOT=str(sdk)):
            try:
                await ordinary(python, root, trusted=True)
                doctor(python, root, trust=True, verified=False)
                print("candidate", label, "structural")
            finally:
                request_watch_stop(root)
                assert wait_for_watch_to_stop(root)
    assert not ran.exists()


if __name__ == "__main__":
    if sys.argv[1] == "stage":
        stage(
            Path(sys.argv[2]),
            Path(sys.argv[3]),
            Path(sys.argv[4]),
            sys.argv[5],
            sys.argv[6],
            Path(sys.argv[7]) if len(sys.argv) > 7 else None,
        )
    else:
        with TemporaryDirectory(dir="/tmp") as tmp, patch.dict(os.environ):
            os.environ.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
            os.environ.update(SYNAPSE_NO_IGNORE_BOOTSTRAP="1", SYNAPSE_SHARED_WATCH="1")
            build, base = Path(sys.argv[1]).resolve(), Path(tmp).resolve()
            asyncio.run(baseline(build, base / "baseline"))
            asyncio.run(candidate(build, base / "candidate"))
