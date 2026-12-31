"""By-name install tests use local release fixtures."""

import json
import runpy
import subprocess
import tarfile
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from synapse import __version__
from synapse.cli import backend_release
from synapse.cli.main import main
from synapse.core.trust import is_trusted
from synapse.core.workspace import data_root

_API = runpy.run_path(str(Path(__file__).parents[2] / "backends/helper_assets.py"))
_TAG = f"v{__version__}"
_COMMIT = "a" * 40
_REPO = "Locker-Room-Tools/synapse"
_GO = b"darwin\narm64\ngo1.26.2\n"
_DOTNET = b" RID: osx-arm64\n  11.0.100 [/dotnet/sdk]\n  Microsoft.NETCore.App 11.0.0 [/dotnet]\n"


@pytest.fixture(params=["darwin-arm64", "linux-amd64", "windows-amd64"])
def target(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    system, machine = {
        "linux-amd64": ("Linux", "x86_64"),
        "darwin-arm64": ("Darwin", "arm64"),
        "windows-amd64": ("Windows", "AMD64"),
    }[request.param]
    monkeypatch.setattr("platform.system", lambda: system)
    monkeypatch.setattr("platform.machine", lambda: machine)
    return str(request.param)


@pytest.fixture
def release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str) -> Path:
    windows = target == "windows-amd64"
    goos, arch = target.split("-")
    identity = {**_API["GO"], "GOOS": goos, "GOARCH": arch}
    build = tmp_path / "out/bin/RoslynProject/release"
    for name in (_API["ENTRY"], _API["HOST"]):
        dll = build / name
        dll.parent.mkdir(parents=True, exist_ok=True)
        dll.write_bytes(b"assembly")
        dll.with_suffix(".runtimeconfig.json").write_text('{"runtimeOptions":{"tfm":"net11.0"}}')
        dll.with_suffix(".deps.json").write_text(
            json.dumps(
                {
                    "runtimeTarget": {"name": "net11.0"},
                    "targets": {"net11.0": {"lib": {"runtime": {dll.name: {}}}}},
                }
            )
        )
    (tmp_path / ("synapse-go.exe" if windows else "synapse-go")).write_bytes(b"program")
    (tmp_path / "notices").mkdir()
    (tmp_path / "roslyn-project").mkdir()
    (tmp_path / "roslyn-project/packages.lock.json").write_text('{"dependencies":{"net11.0":{}}}')
    assets = tmp_path / "assets"
    with patch(
        "subprocess.check_output",
        side_effect=[json.dumps(identity), '{"protocol":"synapse-roslyn/2","provider":"test"}'],
    ):
        _API["process"](assets, _TAG, _COMMIT, tmp_path, target=target, digest=None)

    def simulate(argv: list[str], **kwargs: object) -> bytes | str:
        tool, *args = argv
        if Path(tool).name == "go":
            assert args == ["env", "GOHOSTOS", "GOHOSTARCH", "GOVERSION"]
            return f"{goos}\n{arch}\ngo1.26.2\n".encode()
        if Path(tool).name == "dotnet":
            assert args == ["--info"]
            if windows:
                return (
                    _DOTNET.replace(b"osx-arm64", b"win-x64")
                    .replace(b"/", b"\\")
                    .replace(b"\n", b"\r\n")
                )
            return _DOTNET.replace(b"osx-arm64", _API["RIDS"][target].encode())
        raise AssertionError(argv)

    manifest = json.loads(next(assets.glob("*.json")).read_bytes())
    for family in ("go", "csharp"):
        record = manifest[family]
        assert backend_release.release_asset(family)[0] == record["filename"]
        monkeypatch.setitem(
            backend_release._PINS, (target, family), (record["size"], record["sha256"])
        )
    monkeypatch.setattr(backend_release, "_ROSLYN_PROVIDER", "test")

    def download(url: str, *, timeout: int) -> MagicMock:
        assert url.startswith(f"https://github.com/{_REPO}/releases/download/{_TAG}/")
        name = url.split("/")[-1]
        assert name in {manifest[f]["filename"] for f in ("go", "csharp")}
        response = MagicMock()
        response.__enter__.return_value = response
        response.geturl.return_value = url
        response.read.side_effect = lambda limit: (assets / name).read_bytes()[:limit]
        return response

    monkeypatch.setattr("urllib.request.urlopen", download)
    monkeypatch.setattr("shutil.which", lambda name: str(tmp_path / name))
    monkeypatch.setattr("subprocess.check_output", simulate)
    return assets


@pytest.mark.parametrize("family", ["go", "csharp"])
def test_by_name_and_failed_reinstall(
    release: Path, family: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def go(helper: Path) -> None:
        assert helper.read_bytes() == b"program"
        (helper.parent / "goroot").write_bytes(b"SDK")

    monkeypatch.setattr("synapse.cli.backend.stage_go_sdk", go)
    other = "go" if family == "csharp" else "csharp"
    (release / backend_release.release_asset(other)[0]).unlink()
    args = ["backend", "install", family]
    store = data_root() / "managed" / family
    with patch("synapse.cli.backend.roslyn_provider", return_value="test") as probe:
        assert main(args) == 0
        assert main(args) == 0
        if family == "csharp":
            probe.return_value = "wrong provider"
            assert main(args) == 2
        target = release / backend_release.release_asset(family)[0]
        target.write_bytes(b"x" * target.stat().st_size)
        with patch("synapse.cli.backend.stage_go_sdk", side_effect=AssertionError):
            probe.side_effect = AssertionError
            assert main(args) == 2
    assert (store / "active").read_text() == "v1"
    if family == "go":
        assert next((store / "v1").glob("synapse-go*")).read_bytes() == b"program"
    else:
        assert (store / "v1" / _API["ENTRY"]).read_bytes() == b"assembly"
    assert not (store / "v2").exists()
    assert set(data_root().iterdir()) == {data_root() / "managed"}


@pytest.mark.parametrize("family", ["go", "csharp"])
@pytest.mark.parametrize("fault", ["missing", "corrupt", "oversize", "http"])
def test_reject_before_execution(release: Path, family: str, fault: str) -> None:
    name, size, _ = backend_release.release_asset(family)
    helper = release / name
    if fault == "missing":
        helper.unlink()
    elif fault == "oversize":
        helper.write_bytes(helper.read_bytes() + b"!")
    elif fault == "corrupt":
        helper.write_bytes(b"X" * size)
    with (
        patch("synapse.cli.backend.stage_go_sdk", side_effect=AssertionError),
        patch("synapse.cli.backend.roslyn_provider", side_effect=AssertionError),
        patch("zipfile.ZipFile.extractall", side_effect=AssertionError),
    ):
        if fault == "http":
            with patch("urllib.request.urlopen") as request:
                request.return_value.__enter__.return_value.geturl.return_value = (
                    "http://example.org"
                )
                assert main(["backend", "install", family]) == 2
        else:
            assert main(["backend", "install", family]) == 2
    assert not data_root().exists()


@pytest.mark.parametrize(
    ("family", "sdk"),
    [
        ("go", _GO.replace(b"1.26.2", b"1.26.1")),
        ("go", _GO.replace(b"arm64", b"386")),
        ("csharp", _DOTNET.replace(b"arm64", b"x64")),
        ("csharp", _DOTNET.replace(b"11.0.100", b"10.0.100")),
        ("csharp", _DOTNET.replace(b"11.0.0", b"10.0.0")),
    ],
)
def test_incompatible_sdk_stops_before_download(target: str, family: str, sdk: bytes) -> None:
    sdk = sdk.replace(b"darwin\narm64", target.replace("-", "\n").encode()).replace(
        b"osx-arm64", _API["RIDS"][target].encode()
    )
    with (
        patch("shutil.which", return_value=str(Path.cwd() / "tool")),
        patch("subprocess.check_output", side_effect=[sdk]) as probe,
        patch("urllib.request.urlopen", side_effect=AssertionError),
    ):
        assert main(["backend", "install", family]) == 2
        probe.assert_called_once()
    assert not data_root().exists()


@pytest.mark.parametrize(
    ("system", "machine"), [("Linux", "aarch64"), ("Darwin", "x86_64"), ("Windows", "ARM64")]
)
def test_unsupported_platform_never_downloads(system: str, machine: str) -> None:
    with (
        patch("platform.system", return_value=system),
        patch("platform.machine", return_value=machine),
        patch("urllib.request.urlopen", side_effect=AssertionError),
        patch("subprocess.Popen", side_effect=AssertionError),
    ):
        for family in ("go", "csharp"):
            assert main(["backend", "install", family]) == 2


def test_incomplete_manual_install_never_downloads(target: str) -> None:
    with patch("urllib.request.urlopen", side_effect=AssertionError):
        for flag in ("--helper", "--sha256"):
            with pytest.raises(SystemExit) as exc:
                main(["backend", "install", "go", flag, "value"])
            assert exc.value.code == 2


def _node_archive(files: list[tuple[str, bytes, bytes]]) -> bytes:
    payload = BytesIO()
    with tarfile.open(fileobj=payload, mode="w:gz") as archive:
        for name, kind, contents in files:
            member = tarfile.TarInfo(name)
            member.type = kind
            member.size = len(contents)
            member.linkname = "../outside" if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE) else ""
            archive.addfile(member, BytesIO(contents))
    return payload.getvalue()


@pytest.mark.parametrize(
    ("family", "package", "version", "paths", "command", "reply", "entry"),
    [
        (
            "typescript",
            "typescript",
            "6.0.3",
            ("lib/typescript.js", "lib/lib.d.ts"),
            ["calls.cjs", "./lib/typescript.js"],
            b'{"version":"6.0.3","calls":[{}]}',
            "typescript/calls.cjs",
        ),
        (
            "python",
            "pyright",
            "1.1.414",
            (
                "index.js",
                "langserver.index.js",
                "dist/pyright.js",
                "dist/pyright-langserver.js",
                "dist/vendor.js",
                "dist/pyright-internal.js",
                "dist/typeshed-fallback/stdlib/builtins.pyi",
            ),
            ["index.js", "--version"],
            b"pyright 1.1.414",
            "langserver.index.js",
        ),
    ],
)
def test_node_install_checks_before_switching(
    family: str,
    package: str,
    version: str,
    paths: tuple[str, ...],
    command: list[str],
    reply: bytes,
    entry: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    args = ["backend", "install", family]
    root = tmp_path.resolve() / "project"
    root.mkdir()
    monkeypatch.chdir(root)
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    files = [
        (
            "package/package.json",
            tarfile.REGTYPE,
            json.dumps(
                {"name": package, "version": version, "scripts": {"install": "exit 1"}}
            ).encode(),
        ),
        *((f"package/{path}", tarfile.REGTYPE, b"fixture") for path in paths),
    ]
    payload = _node_archive(files)
    monkeypatch.setitem(
        backend_release._NODE_PINS,
        family,
        (package, version, len(payload), sha256(payload).hexdigest()),
    )
    store = data_root() / "managed" / family
    url = f"https://registry.npmjs.org/{package}/-/{package}-{version}.tgz"
    node = str(tmp_path / "node")
    with patch("shutil.which", return_value=None), patch("urllib.request.build_opener") as opener:
        assert main(args) == 2
        assert "Node.js" in capsys.readouterr().err
        opener.assert_not_called()
    assert not store.exists()
    monkeypatch.setattr("shutil.which", lambda name: node if name == "node" else None)
    with patch("urllib.request.build_opener") as opener, patch("subprocess.run") as probe:
        download = opener.return_value.open
        response = download.return_value.__enter__.return_value
        response.geturl.return_value = url
        response.read.return_value = payload
        probe.return_value.stdout = reply
        assert main(args) == 0
        assert opener.call_args.args[0].max_redirections == 0
        download.assert_called_once_with(url, timeout=60)
        response.read.assert_called_once_with(len(payload) + 1)
        assert probe.call_args.args == ([node, *command],)
        assert probe.call_args.kwargs["cwd"].is_relative_to(store)
        assert Path(capsys.readouterr().out.strip()) == store / "v1" / entry
        assert main(args) == 0
        probe.reset_mock()
        for data in (payload[:-1], payload + b"!", b"x" + payload[1:]):
            response.read.return_value = data
            assert main(args) == 2
            assert "pinned size and SHA-256" in capsys.readouterr().err
        response.geturl.return_value = "http://example.test/other.tgz"
        assert main(args) == 2
        assert "pinned HTTPS registry URL" in capsys.readouterr().err
        response.geturl.return_value = url
        response.read.side_effect = TimeoutError
        assert main(args) == 2
        assert "Cannot download or unpack" in capsys.readouterr().err
        probe.assert_not_called()
        response.read.side_effect = None
        response.read.return_value = payload
        probe.side_effect = subprocess.TimeoutExpired(node, timeout=30)
        assert main(args) == 2
        probe.assert_called_once()
    assert {path.name for path in store.iterdir()} == {"v1", "active"}
    assert (store / "active").read_text() == "v1"
    assert (store / "v1" / entry).is_file()
    assert not is_trusted(root)
    assert not list(root.iterdir())


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("../outside", tarfile.REGTYPE),
        ("/package/outside", tarfile.REGTYPE),
        ("package/../outside", tarfile.REGTYPE),
        ("package/a\\b", tarfile.REGTYPE),
        ("package/C:out", tarfile.REGTYPE),
        ("package/NUL.js", tarfile.REGTYPE),
        ("package/FILE", tarfile.REGTYPE),
        ("package/link", tarfile.SYMTYPE),
        ("package/link", tarfile.LNKTYPE),
        ("package/device", tarfile.CHRTYPE),
    ],
)
def test_node_archive_rejects_unsafe_members(tmp_path: Path, name: str, kind: bytes) -> None:
    payload = _node_archive([("package/file", tarfile.REGTYPE, b"valid"), (name, kind, b"")])
    with pytest.raises(ValueError, match="unsafe archive member"):
        backend_release._extract_node_package(payload, tmp_path / "out")
    assert set((tmp_path / "out").iterdir()) == {tmp_path / "out/file"}
    assert not (tmp_path / "outside").exists()


@pytest.mark.parametrize(
    ("limit", "reason"), [("_MAX_TAR_BYTES", "size limit"), ("_MAX_TAR_FILES", "file limit")]
)
def test_node_archive_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: str, reason: str
) -> None:
    payload = _node_archive([("package/file", tarfile.REGTYPE, b"fixture")])
    monkeypatch.setattr(backend_release, limit, 0)
    with pytest.raises(ValueError, match=reason):
        backend_release._extract_node_package(payload, tmp_path / "out")
