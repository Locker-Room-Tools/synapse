"""Replay independent offline TypeScript and Pyright installs from approved npm tarballs."""

import asyncio
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from unittest.mock import patch

from tree_sitter_language_pack import cache_dir

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.host60 import inventory, selected
from research.navigation.host88 import install
from research.navigation.native91 import CASES, check, fixture
from research.navigation.native93 import call, cli
from research.navigation.native94 import edited, session, structural

PACKAGES = {
    "typescript": ("typescript/lib/typescript.js", "render.tsx", 4),
    "python": ("dist/pyright-langserver.js", "probe.py", 3),
}
PINS = {
    "typescript-6.0.3.tgz": "33cd0ee1beaa8c9e9d15a9da836c62ddea4c34a42d7c2d349dbc80d94165d22a",
    "pyright-1.1.414.tgz": "bf5f473f6167c0d14175492c3263d783b4489a6956e1c06c18e15228e3a3fa42",
}


def unpack(inputs: Path, family: str, slot: str) -> Path:
    _, _, provider, version = CASES[family]
    archive = inputs / f"{provider.lower()}-{version}.tgz"
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == PINS[archive.name]
    work = Path.cwd() / "stage" / slot / family
    work.mkdir(parents=True)
    with tarfile.open(archive) as tar:
        assert all(m.isfile() and m.name.startswith("package/") for m in tar)
        tar.extractall(work, filter="data")
    package = work / "package"
    if family == "typescript":
        package = package.rename(work / family)
        with tarfile.open(next(inputs.glob("*.tar.gz"))) as tar:
            (entry,) = [
                m for m in tar if m.name.partition("/")[2] == "backends/typescript/calls.cjs"
            ]
            assert entry.isfile()
            stream = tar.extractfile(entry)
            assert stream is not None
            driver = stream.read()
            assert (
                hashlib.sha256(driver).hexdigest()
                == "0e8294af23945d13502e2d7738aa635947a388e6dbb0628933377a6f66140242"
            )
            (package / "calls.cjs").write_bytes(driver)
        if slot == "v2":
            keep = {
                "calls.cjs",
                "package.json",
                "LICENSE.txt",
                "ThirdPartyNoticeText.txt",
                "lib/typescript.js",
            }
            for file in inventory(package):
                if file.as_posix() not in keep and not file.match("lib/lib*.d.ts"):
                    (package / file).unlink()
        return work
    if slot == "v2":
        for file in (package / "dist").glob("*.map"):
            file.unlink()
    return package


async def exercise(root: Path, keys: list[str], start: int) -> None:
    _, target, provider, version = CASES[root.name]
    _, filename, line = PACKAGES[root.name]
    source = root / filename
    async with session(root) as public, session(root, trust=True) as client:
        generation = None
        for value in (start, start + 1):
            marker = f"{target}() + {value}"
            if value != start:
                pending = source.with_suffix(".tmp")
                pending.write_text(source.read_text().replace(f"+ {start}", f"+ {value}"))
                pending.replace(source)
            await edited(public, root, keys, marker)
            await structural(public, root, keys, marker, line if root.name == "python" else None)
            await edited(client, root, keys, marker)
            async with asyncio.timeout(60):
                while True:
                    page = await call(client, root, symbols=keys, mode="path", focus="source")
                    cov = page["coverage"]
                    assert cov["scope"] == "verified-backend-calls"
                    if page["status"] == "found":
                        break
                    assert page["status"] in ("unavailable", "stale") and not {
                        "src",
                        "nodes",
                        "hops",
                    }.intersection(page)
                    await asyncio.sleep(0.25)
            assert [n["h"] for n in page["nodes"]] == keys and marker in str(page["src"]), page
            (hop,) = page["hops"]
            assert (hop["file"], hop["line"], hop["res"]) == (filename, line, "backend")
            assert (cov["provider"], cov["version"]) == (provider, version)
            assert cov["generation"] and cov["generation"] != generation
            generation = cov["generation"]
            print("verified", provider, marker, generation)
    assert await check(root, grant=False, installed=True) == keys


async def stage(
    inputs: Path, root: Path, peer: Path, keys: dict[Path, list[str]], slot: str
) -> None:
    store = Path(os.environ["SYNAPSE_DATA_DIR"]) / "managed" / root.name
    artifact = unpack(inputs, root.name, slot)
    expected = inventory(artifact)
    print(
        "layout",
        root.name,
        slot,
        len(expected),
        sum((artifact / p).stat().st_size for p in expected),
    )

    async def probe(data: Path) -> None:
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)):
            sample = Path.cwd() / "smoke" / slot / root.name
            fixture(sample)
            try:
                await check(sample, grant=True, installed=True)
            finally:
                cli("watch", "stop", "--workspace", sample).check_returncode()

    if slot == "v2":
        peer_store = store.with_name(peer.name)
        saved = inventory(store)
        other = inventory(peer_store)
        pointer = (store / "active").stat().st_ino
        missing = artifact / PACKAGES[root.name][0]
        removed = missing.rename(artifact.parent / "removed")
        try:
            await install(root, store, slot, artifact, expected, probe)
        except ValueError as exc:
            assert str(exc) == "Unexpected tool inventory"
        else:
            raise AssertionError("Incomplete package accepted")
        removed.rename(missing)
        assert selected(store) == store / "v1" and not (store / slot).exists()
        assert (store / "active").stat().st_ino == pointer and inventory(store) == saved
        for project in (root, peer):
            assert await check(project, grant=True, installed=True) == keys[project]
        print("rejected", root.name, "retained both selections")
    active = await install(root, store, slot, artifact, expected, probe)
    assert selected(store) == active == store / slot
    if slot == "v2":
        assert inventory(peer_store) == other
        assert await check(peer, grant=True, installed=True) == keys[peer]
    await exercise(root, keys[root], int(slot == "v2"))
    assert inventory(active) == expected
    print("passed", root.name, slot)


async def run(inputs: Path, arm: str) -> None:
    base = Path.cwd()
    assert sys.flags.isolated and Path(sys.prefix) == base / "venv"
    assert Path(os.environ["SYNAPSE_DATA_DIR"]) == base / "data"
    os.environ["NODE_OPTIONS"] = "--no-global-search-paths"
    assert subprocess.check_output(["node", "--version"]).strip() == b"v26.13.0"
    assert subprocess.check_output(["node", "-p", "require('module').globalPaths"]).strip() == b"[]"
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(base / "home")
    shutil.copytree(inputs / "grammars", cache, dirs_exist_ok=True)
    cli("install", "codex", "--offline").check_returncode()
    config = Path.home() / ".codex/config.toml"
    original = config.read_bytes()
    roots = [base / "projects" / family for family in PACKAGES]
    if arm == "reverse":
        roots.reverse()
    keys = {}
    try:
        for root in roots:
            fixture(root)
            if root.name == "typescript":
                source = root / "render.tsx"
                source.write_text(source.read_text().replace("blue()", "blue() + 0"))
            keys[root] = await check(root, grant=False, installed=False)
        for slot in ("v1", "v2"):
            for root, peer in zip(roots, reversed(roots), strict=True):
                await stage(inputs, root, peer, keys, slot)
        assert config.read_bytes() == original
        print("complete", arm)
    finally:
        for root in keys:
            cli("watch", "stop", "--workspace", root).check_returncode()


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3 or sys.argv[2] not in ("forward", "reverse"):
        raise SystemExit("Enable assertions and supply inputs and forward or reverse")
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2]))
