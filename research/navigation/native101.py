"""Exercise an offline Rust tool bundle separately from a project's Cargo registry."""

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession
from tree_sitter_language_pack import cache_dir

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.host60 import inventory, selected
from research.navigation.host88 import install
from research.navigation.native91 import CASES, check, fixture
from research.navigation.native93 import call, cli
from research.navigation.native94 import edited, session, structural

TARGET = "aarch64-apple-darwin"
CRATE = Path("cache/index.crates.io-1949cf8c6b5b557f/itoa-1.0.19.crate")
CHECKSUM = "3bd1574e617a9a6c1f8f8181bd7e841e1f20e4277607ef28945765188d6284d4"
MODULES = Path("scip/node_modules")


def unpack(inputs: Path, folder: Path) -> None:
    pins = {
        "ra.tar.xz": "e2ec83302123119bbe04ed367fbb5d6d3575555faf7870f7b241f5bdeef3e6ed",
        "scip-0.10.0.tgz": "f5b646909c741fc4751c5ea06487b551e20746aacc36ed991551e3bd64cc3a7e",
        "protobuf-2.17.0.tgz": "3a630d8050f699f16588c1286cc7f22a1c8e2610969f5be69bd3cf97967d92ab",
    }
    for name, digest in pins.items():
        assert hashlib.sha256((inputs / name).read_bytes()).hexdigest() == digest
    folder.mkdir()
    with tarfile.open(inputs / "ra.tar.xz") as tar:
        member = tar.getmember(
            f"rust-analyzer-1.92.0-{TARGET}/rust-analyzer-preview/bin/rust-analyzer"
        )
        assert member.isfile()
        stream = tar.extractfile(member)
        assert stream is not None
        raw = stream.read()
        assert (
            hashlib.sha256(raw).hexdigest()
            == "932eb8526229d817d2311b35671f69f6cfd19c1dd0dd225bd11ebc3bfa1303b5"
        )
        analyzer = folder / "rust-analyzer"
        analyzer.write_bytes(raw)
        analyzer.chmod(0o700)
    for name, version in (("@scip-code/scip", "0.10.0"), ("@bufbuild/protobuf", "2.17.0")):
        dest = folder / MODULES / name
        with tarfile.open(inputs / f"{dest.name}-{version}.tgz") as tar:
            assert all(m.isfile() and m.name.startswith("package/") for m in tar)
            tar.extractall(dest.parent, filter="data")
        dest.with_name("package").rename(dest)
        meta = json.loads((dest / "package.json").read_bytes())
        assert (meta["name"], meta["version"]) == (name, version)


def host() -> None:
    assert subprocess.check_output(["node", "--version"]).strip() == b"v26.13.0"
    assert (
        subprocess.check_output(["cargo", "-V"]).strip() == b"cargo 1.92.0 (344c4567c 2025-10-21)"
    )
    rustc = subprocess.check_output(["rustc", "-vV"], text=True).splitlines()
    assert rustc[0] == "rustc 1.92.0 (ded5c06cf 2025-12-08)" and f"host: {TARGET}" in rustc
    lib = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip()) / "lib"
    assert os.environ["DYLD_LIBRARY_PATH"] == str(lib)
    library = lib / "rustlib/src/rust/library"
    assert (library / "core/src/lib.rs").is_file()
    assert (
        hashlib.sha256((library / "Cargo.lock").read_bytes()).hexdigest()
        == "39d9bdea1af81171ad6d7826f895eb7ac1fda41d145ffe67180c367a43a6f530"
    )
    result = subprocess.run(
        [
            "cargo",
            "metadata",
            "--format-version=1",
            "--frozen",
            "--filter-platform",
            TARGET,
            "--manifest-path",
            library / "Cargo.toml",
        ],
        env=dict(os.environ, RUSTC_BOOTSTRAP="1"),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode and "no matching package" in result.stderr, result.stderr
    print("stdlib", result.stderr.splitlines()[0])


def project(root: Path, registry: Path, inputs: Path, locked: bool) -> None:
    fixture(root)
    source = root / "src/lib.rs"
    text = source.read_text().replace("choose() }", "choose() + 0 }")
    if locked:
        shutil.copytree(inputs / "registry/index", registry / "index", dirs_exist_ok=True)
        with (root / "Cargo.toml").open("a") as manifest:
            manifest.write('[dependencies]\nitoa = "=1.0.19"\n')
        text = text.replace("{ 11 }", "{ itoa::Buffer::new().format(11).len() as u32 }")
        subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=root, check=True)
        packages = tomllib.loads((root / "Cargo.lock").read_text())["package"]
        (dep,) = [p for p in packages if p["name"] == "itoa"]
        assert dep["version"] == "1.0.19" and dep["checksum"] == CHECKSUM
        failure = subprocess.run(
            ["cargo", "metadata", "--format-version=1", "--frozen"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert failure.returncode and "itoa v1.0.19" in failure.stderr, failure.stderr
        print("missing", failure.stderr.splitlines()[0])
    source.write_text(text)


async def gap(client: ClientSession, root: Path, keys: list[str], label: str) -> None:
    states = []
    for _ in range(6):
        page = await call(client, root, symbols=keys, mode="path", focus="source")
        cov = page["coverage"]
        assert cov["scope"] == "verified-backend-calls" and "generation" not in cov, page
        assert page["status"] in ("unavailable", "stale") and not {
            "nodes",
            "src",
            "hops",
        }.intersection(page), page
        states.append(page["status"])
        await asyncio.sleep(0.5)
    print(label, states)


async def exercise(root: Path, keys: list[str], registry: Path, inputs: Path, locked: bool) -> None:
    source = root / "src/lib.rs"
    async with session(root) as public, session(root, trust=True) as client:
        if locked:
            await structural(public, root, keys, "choose() + 0", 1)
            await edited(client, root, keys, "choose() + 0")
            await gap(client, root, keys, "absent")
            assert (
                hashlib.sha256((inputs / "registry" / CRATE).read_bytes()).hexdigest() == CHECKSUM
            )
            (registry / CRATE).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(inputs / "registry" / CRATE, registry / CRATE)
        subprocess.run(
            ["cargo", "check", "--frozen", "--target-dir", Path.cwd() / "build"],
            cwd=root,
            check=True,
            timeout=60,
        )
        if locked:
            await gap(client, root, keys, "cache-only")
            assert await check(root, grant=True, installed=True) == keys
            assert "choose() + 0" in source.read_text()
            await gap(client, root, keys, "original-after-fresh-server")
        generation = None
        for value in (int(locked), int(locked) + 1):
            marker = f"choose() + {value}"
            if value:
                pending = source.with_suffix(".tmp")
                pending.write_text(source.read_text().replace(f"+ {value - 1}", f"+ {value}"))
                pending.replace(source)
            await edited(public, root, keys, marker)
            await structural(public, root, keys, marker, 1)
            await edited(client, root, keys, marker)
            async with asyncio.timeout(90):
                while True:
                    page = await call(client, root, symbols=keys, mode="path", focus="source")
                    cov = page["coverage"]
                    assert cov["scope"] == "verified-backend-calls"
                    if page["status"] == "found":
                        break
                    assert page["status"] in ("unavailable", "stale") and not {
                        "nodes",
                        "src",
                        "hops",
                    }.intersection(page)
                    await asyncio.sleep(0.25)
            assert [n["h"] for n in page["nodes"]] == keys and marker in str(page["src"]), page
            (hop,) = page["hops"]
            assert (hop["file"], hop["line"], hop["res"]) == ("src/lib.rs", 1, "backend")
            assert (cov["provider"], cov["version"]) == CASES["rust"][2:]
            assert cov["generation"] and cov["generation"] != generation
            generation = cov["generation"]
            print("verified", marker, generation)


async def run(inputs: Path, arm: str) -> None:
    base = Path.cwd()
    assert sys.flags.isolated and Path(sys.prefix) == base / "venv"
    assert Path(os.environ["SYNAPSE_DATA_DIR"]) == base / "data"
    assert "CARGO_HOME" not in os.environ and Path.home() == base / "home"
    os.environ["NODE_OPTIONS"] = "--no-global-search-paths"
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(base / "home")
    shutil.copytree(inputs / "grammars", cache, dirs_exist_ok=True)
    cli("install", "codex", "--offline").check_returncode()
    config = Path.home() / ".codex/config.toml"
    original = config.read_bytes()
    root = base / "project/rust"
    store = base / "data/managed/rust"
    registry = Path.home() / ".cargo/registry"
    assert not registry.exists()
    host()
    artifact = base / "bundle"
    unpack(inputs, artifact)
    expected = inventory(artifact)
    print("layout", len(expected), sum((artifact / p).stat().st_size for p in expected))
    locked = arm == "locked"
    project(root, registry, inputs, locked)
    before = inventory(root)

    async def probe(data: Path) -> None:
        with patch.dict(
            os.environ, SYNAPSE_DATA_DIR=str(data), CARGO_HOME=str(base / "probe-cargo")
        ):
            sample = base / "smoke/rust"
            fixture(sample)
            try:
                await check(sample, grant=True, installed=True)
            finally:
                cli("watch", "stop", "--workspace", sample).check_returncode()

    try:
        keys = await check(root, grant=False, installed=False)
        active = await install(root, store, "v1", artifact, expected, probe)
        assert inventory(root) == before and selected(store) == active
        saved = inventory(store)
        inode = (store / "active").stat().st_ino
        for rel in (
            Path("rust-analyzer"),
            MODULES / "@scip-code/scip/dist/scip_pb.js",
            MODULES / "@bufbuild/protobuf/dist/esm/index.js",
        ):
            removed = (artifact / rel).rename(base / "removed")
            try:
                await install(root, store, "v2", artifact, expected, probe)
            except ValueError as exc:
                assert str(exc) == "Unexpected tool inventory"
            else:
                raise AssertionError(rel)
            removed.rename(artifact / rel)
            assert selected(store) == active and not (store / "v2").exists()
            assert (store / "active").stat().st_ino == inode and inventory(store) == saved
            print("rejected", rel)
        await exercise(root, keys, registry, inputs, locked)
        for grant in (False, True):
            assert await check(root, grant=grant, installed=True) == keys
        after = inventory(root)
        assert before.keys() == after.keys() and [f for f in before if before[f] != after[f]] == [
            Path("src/lib.rs")
        ]
        assert inventory(store) == saved and config.read_bytes() == original
        assert list(registry.rglob("*.crate")) == ([registry / CRATE] if locked else [])
        print("complete", arm)
    finally:
        cli("watch", "stop", "--workspace", root).check_returncode()


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3 or sys.argv[2] not in ("plain", "locked"):
        raise SystemExit("Enable assertions and supply inputs and plain or locked")
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2]))
