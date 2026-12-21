"""Compare offline Roslyn builds and prebuilt delivery with independent project restores."""

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp import ClientSession
from tree_sitter_language_pack import cache_dir

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.host60 import inventory, selected
from research.navigation.host88 import install
from research.navigation.native91 import check, fixture
from research.navigation.native93 import call, cli
from research.navigation.native94 import edited, session
from research.navigation.pack91 import inventory as manifest

BUILD_HOST = "BuildHost-netcore/Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost.dll"
APPROVED = {
    "binary": "20018c2bc156d6a56a28162a8360534cde7587fffae2ae8ecee8958ff39e5655",
    "source": "c27964d81e9f2f913cf4e8aa5efd404bacbeeaac501fa5b124d26781b5c290fe",
}


def build(inputs: Path, work: Path) -> Path:
    (archive,) = inputs.glob("*.tar.gz")
    with tarfile.open(archive) as source:
        for name in (
            "roslyn/PointFact.cs",
            "roslyn-project/RoslynProject.csproj",
            "roslyn-project/Program.cs",
            "roslyn-project/CallFact.cs",
        ):
            path = "backends/" + name
            (member,) = [m for m in source if m.name.partition("/")[2] == path]
            assert member.isfile()
            stream = source.extractfile(member)
            assert stream is not None
            target = work / "src" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(stream.read())
    output = work / "out"
    result = subprocess.run(
        [
            "dotnet",
            "build",
            work / "src/backends/roslyn-project",
            "-c",
            "Release",
            "--source",
            inputs / "nuget",
            "--artifacts-path",
            output,
            "-p:UseSharedCompilation=false",
            f"-p:PathMap={work}=/_",
            "-warnaserror",
        ],
        env=dict(os.environ, NUGET_PACKAGES=str(work / "packages")),
        capture_output=True,
        text=True,
        timeout=90,
    )
    if result.returncode:
        raise RuntimeError(result.stdout[-1200:], result.stderr[-600:])
    assets = json.loads((output / "obj/RoslynProject/project.assets.json").read_bytes())
    assert list(map(Path, assets["packageFolders"])) == [work / "packages"]
    packages = sorted(n.lower().replace("/", ".") + ".nupkg" for n in assets["libraries"])
    assert packages == sorted(p.name for p in (inputs / "nuget").iterdir())
    print("helper packages", len(packages), packages)
    return output / "bin/RoslynProject/release"


def omissions(inputs: Path, project: Path) -> None:
    feed = Path.cwd() / "feed"
    shutil.copytree(inputs / "nuget", feed)
    for package in sorted(feed.iterdir()):
        package.unlink()
        with TemporaryDirectory() as tmp:
            result = subprocess.run(
                [
                    "dotnet",
                    "restore",
                    project,
                    "--source",
                    feed,
                    "--artifacts-path",
                    Path(tmp) / "out",
                    "--packages",
                    Path(tmp) / "packages",
                    "--no-http-cache",
                ],
                timeout=60,
                text=True,
                capture_output=True,
            )
            assert result.returncode, package
            assets = Path(tmp) / "out/obj/RoslynProject/project.assets.json"
            (error,) = [
                row for row in json.loads(assets.read_bytes())["logs"] if row["level"] == "Error"
            ]
            assert error["code"] == "NU1101" and package.name.startswith(
                error["libraryId"].lower() + "."
            ), error
            print("missing", package.name, error["code"], error["libraryId"])
        shutil.copyfile(inputs / "nuget" / package.name, package)


async def verify(client: ClientSession, root: Path, keys: list[str], value: int) -> str:
    marker = f"Leaf() + {value}"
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
    assert [n["h"] for n in page["nodes"]] == keys and cov["provider"] == "Roslyn"
    (hop,) = page["hops"]
    assert (hop["file"], hop["line"], hop["res"]) == ("Probe.cs", 3, "backend")
    assert marker in str(page["src"])
    print("verified", marker, cov["generation"])
    return str(cov["generation"])


async def run(inputs: Path, arm: str) -> None:
    base = Path.cwd()
    root = base / "projects/csharp"
    store = Path(os.environ["SYNAPSE_DATA_DIR"]) / "managed/csharp"
    assert store.is_relative_to(base) and not store.exists()
    os.environ.update(
        NUGET_PACKAGES=str(base / "project-cache"),
        NUGET_HTTP_CACHE_PATH=str(base / "http"),
        NUGET_PLUGINS_CACHE_PATH=str(base / "plugins"),
        DOTNET_CLI_HOME=str(Path.home()),
    )
    assert subprocess.check_output(["dotnet", "--version"], text=True).strip() == "11.0.100"
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(base / "home")
    shutil.copytree(inputs / "grammars", cache, dirs_exist_ok=True)
    cli("install", "codex", "--offline").check_returncode()
    config = Path.home() / ".codex/config.toml"
    original = config.read_bytes()
    work = base / "builder"
    artifact = build(inputs, work) if arm == "source" else inputs / "csharp"
    files = manifest(artifact)
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    print("release", len(files), sum(int(v[1]) for v in files.values()), digest)
    assert digest == APPROVED[arm]
    expected = inventory(artifact)
    fixture(root)
    assets = root / "obj/project.assets.json"
    restored = json.loads(assets.read_bytes())
    assert not restored["libraries"]
    assert list(map(Path, restored["packageFolders"])) == [base / "project-cache"]
    assert restored["project"]["restore"]["projectPath"] == str(root / "Probe.csproj")
    before = inventory(root)
    stamp = assets.stat()

    async def probe(data: Path) -> None:
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)):
            sample = base / "smoke/csharp"
            fixture(sample)
            try:
                await check(sample, grant=True, installed=True)
            finally:
                cli("watch", "stop", "--workspace", sample).check_returncode()

    try:
        slot = await install(root, store, "v1", artifact, expected, probe)
        assert inventory(root) == before
        keys = await check(root, grant=False, installed=True)
        assert inventory(root) == before
        assert await check(root, grant=True, installed=True) == keys
        first = inventory(root)
        added = sorted(first.keys() - before.keys())
        assert before.items() <= first.items() and added
        assert all(p.is_relative_to("obj/Debug/net11.0") for p in added)
        print("evaluation writes", list(map(str, added)))
        saved = inventory(store)
        pointer = (store / "active").stat().st_ino
        partial = base / "incomplete"
        shutil.copytree(artifact, partial)
        (partial / BUILD_HOST).unlink()
        info = subprocess.check_output(
            ["dotnet", partial / "RoslynProject.dll", "--info"], timeout=10
        )
        assert json.loads(info)["protocol"] == "synapse-roslyn/1"
        try:
            await install(root, store, "v2", partial, expected, probe)
        except ValueError as exc:
            assert str(exc) == "Unexpected tool inventory"
        else:
            raise AssertionError("Missing build host accepted")
        if arm == "source":
            omissions(inputs, work / "src/backends/roslyn-project")
        assert selected(store) == slot and not (store / "v2").exists()
        assert (store / "active").stat().st_ino == pointer and inventory(store) == saved
        async with session(root) as public, session(root, trust=True) as client:
            await edited(public, root, keys, "Leaf() + 0")
            generation = await verify(client, root, keys, 0)
            source = root / "Probe.cs"
            pending = source.with_suffix(".tmp")
            pending.write_text(source.read_text().replace("+ 0", "+ 1"))
            pending.replace(source)
            await edited(public, root, keys, "Leaf() + 1")
            assert await verify(client, root, keys, 1) != generation
        assert await check(root, grant=False, installed=True) == keys
        after = inventory(root)
        assert after.keys() == first.keys() and [p for p in first if first[p] != after[p]] == [
            Path("Probe.cs")
        ]
        assert (assets.stat().st_ino, assets.stat().st_mtime_ns) == (
            stamp.st_ino,
            stamp.st_mtime_ns,
        )
        assert not list((base / "project-cache").rglob("*.nupkg"))
        assert inventory(store) == saved and config.read_bytes() == original
        print("retained v1, unchanged assets and configuration")
    finally:
        cli("watch", "stop", "--workspace", root).check_returncode()


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3 or sys.argv[2] not in APPROVED:
        raise SystemExit("Enable assertions and supply inputs and source or binary")
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2]))
