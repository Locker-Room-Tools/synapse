"""Release verification uses trusted manifest bytes and never probes downloaded executables."""

import json
import os
import runpy
import stat
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

import pytest

api = runpy.run_path(str(Path(__file__).parents[2] / "backends/helper_assets.py"))
TAG = "v1.2.3"
COMMIT = "a" * 40


@pytest.fixture(params=["darwin-arm64", "linux-amd64", "windows-amd64"])
def target(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture
def assets(tmp_path: Path, target: str) -> Path:
    release = tmp_path / "out/bin/RoslynProject/release"
    for name in (api["ENTRY"], api["HOST"], "runtime.dll"):
        file = release / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"assembly")
    executable = "synapse-go.exe" if target == "windows-amd64" else "synapse-go"
    (tmp_path / executable).write_bytes(b"program")
    (tmp_path / "notices").mkdir()
    (tmp_path / "roslyn-project").mkdir()
    (tmp_path / "roslyn-project/packages.lock.json").write_text('{"dependencies":{"net11.0":{}}}')
    root = tmp_path / "assets"
    goos, arch = target.split("-")
    go = {**api["GO"], "GOOS": goos, "GOARCH": arch}
    with patch(
        "subprocess.check_output",
        side_effect=[json.dumps(go), '{"protocol":"synapse-roslyn/2","provider":"test"}'],
    ):
        api["process"](root, TAG, COMMIT, tmp_path, target=target, digest=None)
    return root


def test_round_trip_and_tampering(assets: Path, tmp_path: Path, target: str) -> None:
    manifest = next(assets.glob("*.json"))
    suffix = "" if target == "darwin-arm64" else f"-{target}"
    rid = {"darwin-arm64": "osx-arm64", "linux-amd64": "linux-x64", "windows-amd64": "win-x64"}[
        target
    ]
    extension = ".exe" if target == "windows-amd64" else ""
    assert manifest.name == f"synapse-helpers-1.2.3{suffix}.json"
    data = json.loads(manifest.read_bytes())
    assert data["notices"]["filename"] == f"synapse-notices-1.2.3{suffix}.zip"
    assert data["go"]["filename"] == f"synapse-go-1.2.3-{target}-go1.26.2{extension}"
    assert data["csharp"]["filename"] == f"synapse-roslyn-1.2.3-{rid}-net11.0.zip"
    assert data["csharp"]["rid"] == rid
    digest = api["fingerprint"](manifest)["sha256"]
    stage = tmp_path / "installed"
    with patch("subprocess.check_output", side_effect=AssertionError):
        api["process"](assets, TAG, COMMIT, stage, target=target, digest=digest)
        assert (stage / f"synapse-go{extension}").read_bytes() == b"program"
        assert (stage / "roslyn" / api["HOST"]).read_bytes() == b"assembly"
        assert (stage / "roslyn/runtime.dll").read_bytes() == b"assembly"
        for path in assets.iterdir():
            original = path.read_bytes()
            path.write_bytes(original + b"!")
            with pytest.raises(ValueError):
                api["process"](assets, TAG, COMMIT, tmp_path / "bad", target=target, digest=digest)
            path.write_bytes(original)
        assert not list((tmp_path / "bad").glob("synapse-go*"))


@pytest.mark.parametrize(
    ("family", "field"),
    [
        ("go", "GOOS"),
        ("go", "GOARCH"),
        ("go", "Compiler"),
        ("go", "Protocol"),
        ("csharp", "protocol"),
        ("csharp", "rid"),
        ("csharp", "tested_sdk"),
        ("csharp", "files"),
        ("csharp", "runtime"),
    ],
)
def test_reject_incompatible_metadata(
    assets: Path, tmp_path: Path, target: str, family: str, field: str
) -> None:
    manifest = next(assets.glob("*.json"))
    data = json.loads(manifest.read_bytes())
    if field in {"files", "runtime"}:
        del data[family]["files"][api["HOST"] if field == "files" else "runtime.dll"]
    else:
        data[family][field] = "wrong"
    manifest.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    with pytest.raises(ValueError):
        api["process"](
            assets,
            TAG,
            COMMIT,
            tmp_path / "bad",
            target=target,
            digest=api["fingerprint"](manifest)["sha256"],
        )
    assert not list((tmp_path / "bad").glob("synapse-go*"))


@pytest.mark.parametrize(
    "name", ["../escape", "/absolute", r"a\b", "a/./b", "a//b", "link", "duplicate", "digest"]
)
def test_invalid_zip(tmp_path: Path, name: str) -> None:
    archive = tmp_path / "test.zip"
    item = ZipInfo(name)
    item.external_attr = (stat.S_IFLNK if name == "link" else stat.S_IFREG) << 16
    files = {name: {"size": 1, "sha256": "wrong"}}
    with ZipFile(archive, "w") as z:
        z.writestr(item, b"x")
        if name == "duplicate":
            with pytest.warns(UserWarning, match="Duplicate"):
                z.writestr(item, b"x")
    with pytest.raises(ValueError, match="Unsafe|Duplicate|Invalid digest"):
        api["unpack"](archive, files, tmp_path / "target")
    assert not (tmp_path / "escape").exists()


def test_pack_ignores_build_times_and_permissions(tmp_path: Path) -> None:
    root = tmp_path / "release"
    root.mkdir()
    dll = root / "example.dll"
    dll.write_bytes(b"assembly")
    first = tmp_path / "first.zip"
    second = tmp_path / "second.zip"
    api["pack"](root, first)
    dll.chmod(0o600)
    os.utime(dll, (0, 0))
    api["pack"](root, second)
    assert first.read_bytes() == second.read_bytes()
