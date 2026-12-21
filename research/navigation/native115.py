"""Verify the Go helper upgrade through an offline installed server on macOS."""

import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession
from tree_sitter_language_pack import cache_dir

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.host60 import inventory, selected
from research.navigation.host84 import install
from research.navigation.native91 import fixture
from research.navigation.native93 import call, cli
from research.navigation.native94 import matches_in, session
from research.navigation.native98 import DIGEST, HOST, build, check, unpack

UPDATED = bytes.fromhex("5db74f8d2f889b212327725d7f24d2f859f03800303c49012943c0e6977c756a")
SOURCE = """package probe
import "example.local/probe/pair"
func Single[T any]() {}
func One() { (Single[int])() }
func Two() { pair.Make[int, string]() }
func Dynamic(i int) int { handlers := []func() int{Leaf}; return handlers[i]() }
func Identity[T any](v T) T { return v }
func Argument() int { return Identity[int](1) }
type Box[T any] int
func Convert() Box[int] { return Box[int](1) }
"""


async def path(client: ClientSession, root: Path, pair: list[str]) -> dict[str, Any]:
    async with asyncio.timeout(60):
        while True:
            page = await call(client, root, symbols=pair, mode="path", focus="source")
            cov = page["coverage"]
            assert cov["scope"] == "verified-backend-calls"
            if page["status"] not in ("unavailable", "stale"):
                assert cov["provider"] == "go/packages" and cov["version"] == HOST["Compiler"]
                return page
            assert not {"src", "nodes", "hops"}.intersection(page)
            await asyncio.sleep(0.25)


async def handles(client: ClientSession, root: Path) -> dict[str, str]:
    keys: dict[str, str] = {}
    for file, names in (
        (
            "generic.go",
            ("One", "Two", "Single", "Dynamic", "Identity", "Argument", "Box", "Convert"),
        ),
        ("pair/pair.go", ("Make",)),
        ("excluded.go", ("Excluded",)),
        ("probe.go", ("Leaf", "Start")),
    ):
        rows = await matches_in(client, root, file, *names)
        for name in names:
            (keys[name],) = [h for n, _, h in rows if n == name]
    return keys


async def probe(client: ClientSession, root: Path, *, updated: bool) -> tuple[dict[str, str], str]:
    keys = await handles(client, root)
    generations = set()
    for start, end, line, status in (
        ("Start", "Leaf", 3, "found"),
        ("One", "Single", 4, "found" if updated else "not-found"),
        ("Two", "Make", 5, "found" if updated else "not-found"),
        ("Argument", "Identity", 8, "found" if updated else "not-found"),
        ("Dynamic", "Leaf", 0, "not-found"),
        ("Convert", "Box", 0, "not-found"),
        ("Two", "Excluded", 0, "outside-build"),
    ):
        pair = [keys[start], keys[end]]
        page = await path(client, root, pair)
        assert page["status"] == status, page
        cov = page["coverage"]
        generations.add(cov["generation"])
        if status == "found":
            assert [node["h"] for node in page["nodes"]] == pair
            (hop,) = page["hops"]
            file = "probe.go" if start == "Start" else "generic.go"
            assert (hop["file"], hop["line"], hop["res"]) == (file, line, "backend")
            src = page["src"][hop["src"]]
            lo, hi = src["lines"]
            assert lo <= line <= hi
            assert src["text"] == "\n".join((root / file).read_text().splitlines()[lo - 1 : hi])
        else:
            assert not {"src", "nodes", "hops"}.intersection(page)
            if status == "outside-build":
                assert cov["outside_build"] == ["end"] and cov["visited"] == 0
            else:
                assert "outside_build" not in cov and not cov["limits_hit"]
        print(start, end, status)
    (generation,) = generations
    return keys, generation


def go_fixture(root: Path) -> None:
    fixture(root)
    (root / "generic.go").write_text(SOURCE)
    (root / "pair").mkdir()
    (root / "pair/pair.go").write_text("package pair\nfunc Make[K, V any]() {}\n")
    (root / "excluded.go").write_text("//go:build linux\n\npackage probe\nfunc Excluded() {}\n")


async def negative_controls(root: Path, keys: dict[str, str]) -> None:
    async with session(root) as untrusted:
        for start, end in (("One", "Single"), ("Dynamic", "Leaf"), ("Convert", "Box")):
            result = await call(untrusted, root, symbols=[keys[start], keys[end]], mode="path")
            assert result["coverage"]["scope"] == "indexed-exact-scoped-calls"
            assert result["status"] == "not-found" and "hops" not in result, result


async def run(inputs: Path, source: bool) -> None:
    base = Path.cwd()
    root = base / "projects/go"
    store = Path(os.environ["SYNAPSE_DATA_DIR"]) / "managed/go"
    assert store.is_relative_to(base) and not store.exists()
    assert "GOROOT" not in os.environ and os.environ["GOPROXY"] == "off"
    os.environ.update(
        GOMAXPROCS="1",
        GOMODCACHE=str(base / "modules"),
        GOCACHE=str(base / "build"),
        GOVCS="*:off",
        GONOPROXY="none",
        CGO_ENABLED="0",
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
    if source:
        project = unpack(inputs)
        before = inventory(project)
        artifact = build(project, inputs / "proxy", "complete", expected=UPDATED)
        assert inventory(project) == before
    else:
        assert not (inputs / "proxy").exists() and not list(inputs.glob("*.tar.gz"))
        artifact = inputs / "synapse-go"
    go_fixture(root)
    first = install(root, store, "v1", inputs / "historical", DIGEST, HOST, sdk=sdk)
    assert (first / "goroot").read_bytes() == str(sdk).encode()
    original = inventory(store)
    try:
        pair = await check(root, trust=False)
        async with session(root, trust=True) as old:
            keys, generation = await probe(old, root, updated=False)
            assert pair == [keys["Start"], keys["Leaf"]]
            try:
                install(root, store, "v2", artifact, DIGEST, HOST, sdk=sdk)
            except ValueError as exc:
                assert str(exc) == "Unexpected helper contents"
            else:
                raise AssertionError("Replaced helper accepted under the historical digest")
            assert inventory(store) == original and selected(store) == first
            second = install(root, store, "v2", artifact, UPDATED, HOST, sdk=sdk)
            assert (second / "goroot").read_bytes() == str(sdk).encode()
            assert selected(store) == second
            active = inventory(store)
            assert await probe(old, root, updated=False) == (keys, generation)
            async with session(root, trust=True) as new:
                fresh, current = await probe(new, root, updated=True)
                assert fresh == keys and current != generation
        assert await check(root, trust=False) == pair
        await negative_controls(root, keys)
        assert config.read_bytes() == initial and inventory(store) == active
        assert not list((base / "modules").rglob("*.zip"))
        print("verified upgrade", second.name, "unchanged handles and configuration")
    finally:
        cli("watch", "stop", "--workspace", root).check_returncode()


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3 or sys.argv[2] not in ("source", "binary"):
        raise SystemExit("Enable assertions and supply inputs and source or binary")
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2] == "source"))
