"""Exercise an offline Roslyn update and separate project writes from tool changes."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation import native63
from research.navigation.host60 import Inventory, inventory, selected
from research.navigation.host63 import BUILD_HOST
from research.navigation.native25 import save
from research.navigation.native63 import probe
from research.navigation.native84 import doctor
from research.navigation.native89 import fixture, stage, stop

ASSETS = Path("obj/project.assets.json")
HELPER = Path("RoslynProject.dll")


def project_changes(root: Path, before: Inventory, label: str) -> Inventory:
    after = inventory(root)
    added = sorted(after.keys() - before.keys())
    changed = sorted(p for p in before if before[p] != after.get(p))
    print("project", label, "new", list(map(str, added)), "changed", list(map(str, changed)))
    assert all(p.is_relative_to("obj/Debug/net11.0") for p in added)
    assert changed == ([] if label == "first" else [Path("Probe.cs")])
    assert after[ASSETS] == before[ASSETS]
    return {p: after[p] for p in added}


async def missing_host(build: Path, root: Path, store: Path, python: Path) -> None:
    data = root.parent / "incomplete"
    partial = data / "managed/csharp/v2"
    shutil.copytree(build / "artifact/csharp", partial)
    (partial / BUILD_HOST).unlink()
    before = (store / "active").stat().st_ino
    try:
        await stage(build, root, store, "v2", partial)
    except ValueError as exc:
        assert str(exc) == "Unexpected tool inventory"
    else:
        raise AssertionError("Published without the MSBuild host")
    assert (store / "active").stat().st_ino == before and selected(store) == store / "v1"
    assert not (store / "v2").exists()
    # Bypass staging only in an isolated control to exercise the installed guard.
    info = json.loads(
        subprocess.check_output(["dotnet", partial / HELPER, "--info"], cwd=partial, timeout=10)
    )
    assert info["protocol"] == "synapse-roslyn/1"
    print("rejected", BUILD_HOST, "info", info["provider"])
    (partial.parent / "active").write_bytes(b"v2")
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)):
        try:
            doctor(python, root, trust=True, verified=False)
            async with probe(python, root, "missing-host", None):
                pass
        finally:
            stop(root)


async def run(build: Path, base: Path) -> None:
    python = build / "venv/bin/python"
    root, data = base / "csharp", base / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    store = data / "managed/csharp"
    source = fixture(root)
    original = source.read_text()
    before = inventory(root)
    assets = (root / ASSETS).stat()
    assert json.loads((root / ASSETS).read_bytes())["project"]["restore"]["projectPath"] == str(
        root / "Probe.csproj"
    )
    expected = inventory(build / "approved/csharp")
    assert HELPER in expected and Path(BUILD_HOST) in expected
    print("restore", before[ASSETS][1].hex(), sorted(map(str, before)))
    try:
        one = await stage(build, root, store, "v1")
        two = store / "v2"
        assert selected(store) == one and inventory(root) == before
        await missing_host(build, root, store, python)
        assert inventory(root) == before
        doctor(python, root, trust=False, verified=False)
        async with probe(python, root, "untrusted", None, trusted=False) as public:
            assert inventory(root) == before
            doctor(python, root, trust=True, verified=True)
            assert inventory(root) == before
            async with probe(python, root, "original", one) as first:
                await first(0)
                generated = project_changes(root, before, "first")
                old_pointer = (store / "active").stat().st_ino
                child = subprocess.run(
                    [
                        sys.executable,
                        "-u",
                        "-m",
                        "research.navigation.native89",
                        "interrupt",
                        build,
                        root,
                        store,
                    ],
                    timeout=120,
                )
                assert child.returncode == 89
                assert selected(store) == one and (store / "active").stat().st_ino == old_pointer
                assert inventory(two) == expected
                staged = [(two / p).stat().st_ino for p in (HELPER, BUILD_HOST)]
                async with probe(python, root, "interrupted", one) as restart:
                    await restart(0)
                assert await stage(build, root, store, "v2") == two and selected(store) == two
                assert staged == [(two / p).stat().st_ino for p in (HELPER, BUILD_HOST)]
                doctor(python, root, trust=True, verified=True)
                async with probe(python, root, "updated", two) as second:
                    await second(0)
                    save(source, original.replace("+ 0", "+ 1"))
                    await asyncio.gather(first(1), second(1), public(1))
                    assert project_changes(root, before, "updated") == generated
                    assert await stage(build, root, store, "v1") == one and selected(store) == one
                    async with probe(python, root, "rollback", one) as rollback:
                        await rollback(1)
                        save(source, original.replace("+ 0", "+ 2"))
                        await asyncio.gather(first(2), second(2), rollback(2), public(2))
        doctor(python, root, trust=True, verified=True)
        doctor(python, root, trust=False, verified=False)
        with patch.object(native63, "ENTRY", None):
            async with probe(python, root, "fresh", one) as fresh:
                await fresh(2)
        assert project_changes(root, before, "rollback") == generated
        final = (root / ASSETS).stat()
        assert (assets.st_ino, assets.st_mtime_ns) == (final.st_ino, final.st_mtime_ns)
        assert inventory(one) == inventory(two) == inventory(build / "artifact/csharp") == expected
        print("preserved", len(expected), "files per slot and original restore assets")
    finally:
        stop(root)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run the replay with assertions enabled")
    os.environ.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
    os.environ["REPLAY_OBSERVE_ONLY"] = "1"
    with TemporaryDirectory(dir="/tmp") as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
