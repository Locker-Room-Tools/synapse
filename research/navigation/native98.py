"""Check offline Go delivery with a prebuilt helper or a local module proxy."""

import asyncio
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from tree_sitter_language_pack import cache_dir

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.host60 import inventory, selected
from research.navigation.host84 import install
from research.navigation.native91 import fixture
from research.navigation.native93 import call, cli
from research.navigation.native94 import edited, matches_in, session

HOST = dict(GOOS="darwin", GOARCH="arm64", Compiler="go1.26.2")
DIGEST = bytes.fromhex("40a0bdfd037d5c9415341452f3c231e1d675aa0abc0235789badf4becac3f370")


def unpack(inputs: Path) -> Path:
    (archive,) = inputs.glob("*.tar.gz")
    root = Path.cwd() / "source"
    root.mkdir()
    with tarfile.open(archive) as source:
        for name in ("go.mod", "go.sum", "main.go"):
            (member,) = [m for m in source if m.name.partition("/")[2] == f"backends/go/{name}"]
            assert member.isfile()
            stream = source.extractfile(member)
            assert stream is not None
            (root / name).write_bytes(stream.read())
    return root


def build(
    root: Path, proxy: Path | None, label: str, *, missing: str = "", expected: bytes = DIGEST
) -> Path:
    work = Path.cwd() / label
    work.mkdir()
    artifact = work / "synapse-go"
    env = dict(
        os.environ,
        GOPROXY=proxy.as_uri() if proxy else "off",
        GOMODCACHE=str(work / "modules"),
        GOCACHE=str(work / "build"),
        CGO_ENABLED="0",
    )
    result = subprocess.run(
        [
            "go",
            "build",
            "-mod=readonly",
            "-trimpath",
            "-buildvcs=false",
            "-ldflags=-s -w",
            "-o",
            artifact,
            ".",
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if missing:
        assert result.returncode and not artifact.exists(), result
        assert missing in result.stderr, result.stderr
        print("rejected", label, result.stderr.splitlines()[-1])
    else:
        if result.returncode:
            raise RuntimeError(result.stderr)
        assert hashlib.sha256(artifact.read_bytes()).digest() == expected
        print("built", artifact.stat().st_size, expected.hex())
    return artifact


async def check(root: Path, *, trust: bool, edit: bool = False) -> list[str]:
    async with session(root, trust=trust) as client:
        rows = await matches_in(client, root, "probe.go", "Start", "Leaf")
        names = {name: key for name, _, key in rows}
        pair = [names["Start"], names["Leaf"]]
        generation = ""
        for n in range(2 if edit else 1):
            marker = f"Leaf() + {n}"
            if n:
                file = root / "probe.go"
                tmp = file.with_suffix(".tmp")
                tmp.write_text(file.read_text().replace("+ 0", "+ 1"))
                tmp.replace(file)
            await edited(client, root, pair, marker)
            async with asyncio.timeout(60):
                while True:
                    page = await call(client, root, symbols=pair, mode="path", focus="source")
                    cov = page["coverage"]
                    if page["status"] == "found":
                        break
                    assert trust and page["status"] in ("unavailable", "stale"), page
                    assert not {"src", "nodes", "hops"}.intersection(page)
                    await asyncio.sleep(0.2)
            assert [node["h"] for node in page["nodes"]] == pair
            (hop,) = page["hops"]
            assert hop["file"] == "probe.go" and hop["line"] == 3 and marker in str(page["src"])
            if trust:
                assert cov["scope"] == "verified-backend-calls" and cov["provider"] == "go/packages"
                assert hop["res"] == "backend" and cov["generation"] != generation
                generation = cov["generation"]
            else:
                assert cov["scope"] == "indexed-exact-scoped-calls" and "generation" not in cov
            print("path", cov["scope"], marker, generation or "-")
        return pair


async def run(inputs: Path, source: bool) -> None:
    base = Path.cwd()
    root = base / "projects/go"
    store = Path(os.environ["SYNAPSE_DATA_DIR"]) / "managed/go"
    assert store.is_relative_to(base) and not store.exists()
    assert "GOROOT" not in os.environ and os.environ["GOPROXY"] == "off"
    os.environ.update(
        GOMODCACHE=str(base / "modules"),
        GOCACHE=str(base / "build"),
        GOVCS="*:off",
        GONOPROXY="none",
    )
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(base / "home")
    shutil.copytree(inputs / "grammars", cache, dirs_exist_ok=True)
    cli("install", "codex", "--offline").check_returncode()
    config = Path.home() / ".codex/config.toml"
    initial = config.read_bytes()
    sdk = Path(subprocess.check_output(["go", "env", "GOROOT"], text=True).strip()).resolve(
        strict=True
    )
    fixture(root)
    subprocess.run(["go", "build", "-mod=readonly", "."], cwd=root, check=True, timeout=60)
    try:
        pair = await check(root, trust=False)
        if source:
            project = unpack(inputs)
            original = inventory(project)
            proxy = inputs / "proxy"
            artifact = build(project, proxy, "complete")
        else:
            assert not (inputs / "proxy").exists() and not list(inputs.glob("*.tar.gz"))
            artifact = inputs / "synapse-go"
        slot = install(root, store, "v1", artifact, DIGEST, HOST, sdk=sdk)
        assert (slot / "goroot").read_bytes() == str(sdk).encode()
        before = inventory(store)
        assert await check(root, trust=False) == pair
        assert await check(root, trust=True) == pair
        partial = base / "truncated"
        partial.write_bytes(artifact.read_bytes()[:64])
        try:
            install(root, store, "v2", partial, DIGEST, HOST, sdk=sdk)
        except ValueError as exc:
            assert str(exc) == "Unexpected helper contents"
        else:
            raise AssertionError("Truncated executable accepted")
        assert selected(store) == slot and inventory(store) == before
        if source:
            build(project, None, "empty", missing="module lookup disabled")
            files = sorted(inventory(proxy))
            assert len(files) == 6
            for path in files:
                label = f"{path.parts[2]}{path.suffix}"
                mirror = base / f"without-{label}"
                shutil.copytree(proxy, mirror)
                (mirror / path).unlink()
                build(project, mirror, f"missing-{label}", missing=path.as_posix())
            assert inventory(project) == original
        assert (
            selected(store) == slot and inventory(store) == before and not (store / "v2").exists()
        )
        assert await check(root, trust=True, edit=True) == pair
        assert config.read_bytes() == initial and inventory(store) == before
        assert not list((base / "modules").rglob("*.zip"))
        print("retained", slot.name, "configuration unchanged")
    finally:
        cli("watch", "stop", "--workspace", root).check_returncode()


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3 or sys.argv[2] not in ("source", "binary"):
        raise SystemExit("Enable assertions and supply inputs and source or binary")
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2] == "source"))
