"""Host trust and project discovery do not require an installed analyzer."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.core.watch import approved_workspace, project_workspace
from synapse.core.watch.project import _inputs, _manifest, _restored_build
from synapse.core.workspace import data_root

TRUST = "SYNAPSE_TRUSTED_WORKSPACE"
BUILD_HOST = "BuildHost-netcore/Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost.dll"


def tool_directory(family: str, fixed: str, managed: bool) -> Path:
    if not managed:
        return data_root() / fixed
    store = data_root() / "managed" / family
    store.mkdir(parents=True)
    (store / "active").write_bytes(b"v2")
    return store / "v2"


@pytest.mark.parametrize(
    ("family", "manifest", "fixed", "entry", "required"),
    [
        ("go", "go.mod", "bin", "synapse-go.exe" if os.name == "nt" else "synapse-go", None),
        ("csharp", "App.csproj", "roslyn", "RoslynProject.dll", BUILD_HOST),
        (
            "python",
            "pyrightconfig.json",
            "pyright",
            "langserver.index.js",
            "dist/pyright-langserver.js",
        ),
    ],
)
def test_invalid_managed_files_prevent_probes_and_fixed_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    family: str,
    manifest: str,
    fixed: str,
    entry: str,
    required: str | None,
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    (root / manifest).touch()
    monkeypatch.setenv(TRUST, str(root))
    slot = tool_directory(family, fixed, True)
    for folder in (data_root() / fixed, slot):
        folder.mkdir(parents=True)
        (folder / entry).touch()
        if family == "python":
            (folder / "index.js").touch()
            (folder / "package.json").touch()
        if required:
            (folder / required).parent.mkdir()
            (folder / required).touch()

    missing = slot / (required or entry)
    missing.unlink()
    with (
        patch("synapse.core.watch.project._probe") as probe,
        patch("synapse.core.watch.project.which") as find,
        patch("synapse.core.watch.project._restored_build") as restore,
    ):
        if family == "csharp":
            (root / "obj").mkdir()
            (root / "obj/project.assets.json").touch()
        assert project_workspace(root) is None
        if os.name == "posix":
            missing.symlink_to(data_root() / fixed / (required or entry))
            assert project_workspace(root) is None
        restore.assert_not_called()
        find.assert_not_called()
        probe.assert_not_called()


@pytest.mark.parametrize("managed", [False, True])
def test_only_exact_host_root_and_external_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, managed: bool
) -> None:
    root = tmp_path / "module"
    root.mkdir()
    module = root / "go.mod"
    module.write_text("module local")
    helper = tool_directory("go", "bin", managed) / (
        "synapse-go.exe" if os.name == "nt" else "synapse-go"
    )
    helper.parent.mkdir(parents=True)
    helper.touch()
    with patch("synapse.core.watch.project.subprocess.run") as run:
        for grant in ("", "1", ".", str(tmp_path), str(root / "sub")):
            monkeypatch.setenv(TRUST, grant)
            assert project_workspace(root) is None
        monkeypatch.setenv(TRUST, str(root))
        module.unlink()
        assert project_workspace(root) is None
        module.touch()
        with monkeypatch.context() as scoped:
            scoped.setenv("SYNAPSE_DATA_DIR", str(root))
            local = root / "bin" / helper.name
            local.parent.mkdir()
            local.touch()
            assert project_workspace(root) is None
        run.assert_not_called()
        run.side_effect = subprocess.TimeoutExpired("probe", 2)
        assert project_workspace(root) is None
        run.side_effect = None
        for value in (b"bad", b"[]", b'{"Protocol":"synapse-go/1"}'):
            run.return_value.stdout = value
            assert project_workspace(root) is None
        run.return_value.stdout = json.dumps(
            dict(Protocol="synapse-go/1", Compiler="go1.26", GOOS="linux", GOARCH="amd64")
        )
        host = project_workspace(root)
        assert host and host.root == root and host.path_languages == ("go",)
        assert run.call_args.args[0] == [helper, "--info"]


@pytest.mark.parametrize("managed", [False, True])
def test_go_sdk_selection_is_scoped_to_trusted_managed_launches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, managed: bool
) -> None:
    root = tmp_path / "module"
    root.mkdir()
    (root / "go.mod").touch()
    slot = tool_directory("go", "bin", managed)
    slot.mkdir(parents=True)
    suffix = ".exe" if os.name == "nt" else ""
    helper = slot / ("synapse-go" + suffix)
    helper.touch()
    sdk = tmp_path / "host sdk"
    go = sdk / "bin" / ("go" + suffix)
    compiler = sdk / "pkg/tool/linux_amd64" / ("compile" + suffix)
    runtime = sdk / "src/runtime/runtime.go"
    for path in (go, compiler, runtime):
        path.parent.mkdir(parents=True)
        path.touch(mode=0o700)
    record = slot / "goroot"
    record.write_bytes(str(sdk).encode())
    monkeypatch.setenv("GOROOT", "stale")
    monkeypatch.delenv(TRUST, raising=False)
    info = dict(Protocol="synapse-go/1", Compiler="go1.26", GOOS="linux", GOARCH="amd64")
    identity = dict(GOHOSTOS="linux", GOHOSTARCH="amd64", GOVERSION="go1.26")

    def probe(command: list[Path | str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        assert kwargs["cwd"] == slot
        env = kwargs["env"]
        assert isinstance(env, dict) and env["GOROOT"] == (str(sdk) if managed else "stale")
        if command[0] == go:
            assert managed and env["GOTOOLCHAIN"] == "local" and env["GOPROXY"] == "off"
            result = identity
        else:
            assert command == [helper, "--info"]
            result = info
        return subprocess.CompletedProcess(command, 0, json.dumps(result).encode())

    with patch("synapse.core.watch.project.subprocess.run", side_effect=probe) as run:
        assert project_workspace(root) is None
        run.assert_not_called()
        monkeypatch.setenv(TRUST, str(root))
        assert project_workspace(root)
        assert run.call_count == (2 if managed else 1)
        assert os.environ["GOROOT"] == "stale"
        if not managed:
            return
        for key in identity:
            with patch.dict(identity, {key: "wrong"}):
                assert project_workspace(root) is None
        runtime.unlink()
        assert project_workspace(root) is None
        runtime.touch()
        compiler.unlink()
        assert project_workspace(root) is None
        if os.name == "posix":
            compiler.symlink_to(go)
            assert project_workspace(root) is None


@pytest.mark.skipif(os.name == "nt", reason="Requires POSIX links and FIFO")
def test_invalid_go_sdk_never_uses_ambient_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "module"
    root.mkdir()
    (root / "go.mod").touch()
    monkeypatch.setenv(TRUST, str(root))
    slot = tool_directory("go", "bin", True)
    slot.mkdir()
    (slot / "synapse-go").touch()
    record = slot / "goroot"
    sdk = tmp_path / "sdk"
    go = sdk / "bin/go"
    go.parent.mkdir(parents=True)
    go.touch(mode=0o700)
    for folder in (sdk, root):
        runtime = folder / "src/runtime/runtime.go"
        runtime.parent.mkdir(parents=True)
        runtime.touch()
    (root / "bin").mkdir()
    (root / "bin/go").touch(mode=0o700)
    monkeypatch.setenv("GOROOT", str(sdk))
    raw = str(sdk).encode()
    with patch("synapse.core.watch.project.subprocess.run") as run:
        for bad in (
            b"",
            b"relative",
            b"\xff",
            b"x" * 4097,
            raw + b"\n",
            raw + b"/",
            raw + b"/../sdk",
            str(root).encode(),
            str(root.with_name("MODULE")).encode(),
            str(root / "sdk").encode(),
            str(tmp_path).encode(),
        ):
            record.write_bytes(bad)
            assert project_workspace(root) is None
        record.unlink()
        os.mkfifo(record)
        assert project_workspace(root) is None
        record.unlink()
        target = tmp_path / "target"
        record.symlink_to(target)
        assert project_workspace(root) is None
        target.write_bytes(raw)
        assert project_workspace(root) is None
        record.unlink()
        record.hardlink_to(target)
        assert project_workspace(root) is None
        record.unlink()
        record.write_bytes(raw)
        go.unlink()
        go.symlink_to(target)
        assert project_workspace(root) is None
        go.unlink()
        go.hardlink_to(target)
        assert project_workspace(root) is None
        run.assert_not_called()


def test_inventory_with_local_module(tmp_path: Path) -> None:
    for name in ("go.mod", "go.sum", "ignored.md", "lib/go.mod", "lib/run.go", ".git/ignored.go"):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(name)
    assert set(_inputs(tmp_path, "go.mod")) == {"go.mod", "go.sum", "lib/go.mod", "lib/run.go"}
    (tmp_path / "go.mod").unlink()
    with pytest.raises(ValueError, match="Missing"):
        _inputs(tmp_path, "go.mod")


@pytest.mark.skipif(os.name == "nt", reason="Requires symlinks")
def test_reject_linked_inputs_and_helper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "module"
    root.mkdir()
    (root / "go.mod").touch()
    target = root / "local.go"
    target.touch()
    (root / "linked.go").symlink_to(target)
    with pytest.raises(ValueError, match="Unsupported"):
        _inputs(root, "go.mod")
    helper = data_root() / "bin" / "synapse-go"
    helper.parent.mkdir(parents=True)
    helper.symlink_to(target)
    monkeypatch.setenv(TRUST, str(root))
    with patch("synapse.core.watch.project.subprocess.run") as run:
        assert project_workspace(root) is None
        run.assert_not_called()


def test_cargo_inventory_requires_unique_root_and_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    names = {
        "Cargo.toml",
        "Cargo.lock",
        "rust-toolchain",
        ".cargo/config",
        "lib/Cargo.toml",
        "lib/src/lib.rs",
        "lib/build.rs",
        ".cargo/config.toml",
    }
    for name in names | {"target/generated.rs", ".git/test.rs", "README.md"}:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    assert set(_inputs(root, "Cargo.toml")) == names
    (root / "go.mod").touch()
    monkeypatch.setenv(TRUST, str(root))
    with patch("synapse.core.watch.project.subprocess.run") as run:
        assert project_workspace(root) is None
        run.assert_not_called()
    with pytest.raises(ValueError, match="ambiguous"):
        _inputs(root, "Cargo.toml")
    (root / "go.mod").unlink()
    (root / "Cargo.lock").unlink()
    with pytest.raises(ValueError, match="Cargo.lock"):
        _inputs(root, "Cargo.toml")


def test_invalid_selection_never_uses_available_fixed_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "Cargo.toml").touch()
    monkeypatch.setenv(TRUST, str(root))
    name = "rust-analyzer.exe" if os.name == "nt" else "rust-analyzer"
    fixed = data_root() / "bin" / name
    fixed.parent.mkdir(parents=True)
    fixed.touch()
    family = data_root() / "managed/rust"
    slot = family / "v1"
    slot.mkdir(parents=True)
    (slot / name).touch()
    pointer = family / "active"
    with patch("synapse.core.watch.project._rust_workspace") as select:
        assert project_workspace(root) is select.return_value
        select.assert_called_once_with(
            root, fixed, data_root() / "scip", managed=False, paired=False
        )
        select.reset_mock()
        for value in (b"", b"v2", b"v1\n", b"../v1", b"v1\x00", b"\xff", b"v1" * 100):
            pointer.write_bytes(value)
            assert project_workspace(root) is None
        pointer.unlink()
        pointer.mkdir()
        assert project_workspace(root) is None
        pointer.rmdir()
        pointer.write_bytes(b"v1")
        (slot / name).unlink()
        assert project_workspace(root) is None
        select.assert_not_called()
        (slot / name).touch()
        select.return_value = None
        with patch("synapse.core.watch.project._manifest", wraps=_manifest) as manifest:
            assert project_workspace(root) is None
            manifest.assert_called_once_with(root)
        select.assert_called_once_with(root, slot / name, slot / "scip", managed=True, paired=False)


@pytest.mark.skipif(os.name == "nt", reason="Requires symlinks")
def test_managed_paths_must_be_external_and_unlinked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "Cargo.toml").touch()
    monkeypatch.setenv(TRUST, str(root))
    store = data_root() / "managed/rust"
    slot = store / "v1"
    slot.mkdir(parents=True)
    (slot / "rust-analyzer").touch()
    pointer = store / "active"
    pointer.write_bytes(b"v1")
    with patch("synapse.core.watch.project._rust_workspace") as select:
        for path in (pointer, slot / "rust-analyzer", slot, store):
            saved = path.rename(root / path.name)
            path.symlink_to(saved, target_is_directory=saved.is_dir())
            assert project_workspace(root) is None
            path.unlink()
            saved.rename(path)
        (slot / "Cargo.toml").touch()
        monkeypatch.setenv(TRUST, str(slot))
        assert project_workspace(slot) is None
        select.assert_not_called()


@pytest.mark.parametrize("managed", [False, True])
def test_rust_probes_require_external_tools_and_exact_grant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, managed: bool
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "Cargo.toml").touch()
    base = data_root() / "managed/rust/v2" if managed else data_root()
    tools = base if managed else base / "bin"
    tools.mkdir(parents=True)
    if managed:
        (base.parent / "active").write_bytes(b"v2")
    (tools / ("rust-analyzer.exe" if os.name == "nt" else "rust-analyzer")).touch()
    for package in ("@scip-code/scip", "@bufbuild/protobuf"):
        folder = base / "scip/node_modules" / package
        folder.mkdir(parents=True)
        (folder / "package.json").touch()
    with (
        patch("synapse.core.watch.project._probe") as probe,
        patch("synapse.core.watch.project.which") as find,
    ):
        monkeypatch.setenv(TRUST, str(tmp_path))
        assert project_workspace(root) is None
        find.assert_not_called()
        monkeypatch.setenv(TRUST, str(root))
        find.return_value = str(root / "node")
        assert project_workspace(root) is None
        probe.assert_not_called()
        find.return_value = str(tools / "host")
        version = b"rust-analyzer fixture"
        if managed:
            probe.side_effect = [version]
            assert project_workspace(root) is None
            version = b"rust-analyzer 1.92.0 (ded5c06c 2025-12-08)"
        probe.side_effect = [version, b"missing scip"]
        assert project_workspace(root) is None
        probe.side_effect = [
            version,
            b"rust-analyzer scip --config-path",
            b"",
            b"cargo",
            b"host: test-target",
        ]
        host = project_workspace(root)
        assert host and host.root == root and host.path_languages == ("rust",)
        assert all(call.kwargs["cwd"] == base / "scip" for call in probe.call_args_list)
        assert [c.kwargs.get("timeout", 2) for c in probe.call_args_list[-5:]] == [5, 2, 2, 2, 2]


@pytest.mark.parametrize("managed", [False, True])
def test_csharp_startup_requires_a_single_restored_project_and_matching_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, managed: bool
) -> None:
    root = tmp_path / "workspace"
    assets = root / "obj/project.assets.json"
    assets.parent.mkdir(parents=True)
    project = root / "App.csproj"
    project.touch()
    helper = tool_directory("csharp", "roslyn", managed) / "RoslynProject.dll"
    helper.parent.mkdir(parents=True)
    helper.touch()
    if managed:
        host_dll = helper.parent / BUILD_HOST
        host_dll.parent.mkdir()
        host_dll.touch()
    dotnet = data_root() / "dotnet"
    dotnet.touch()
    monkeypatch.setenv(TRUST, str(root))

    def restore(path: Path, *frameworks: str) -> None:
        assets.write_text(
            json.dumps(
                dict(
                    project=dict(
                        restore=dict(projectPath=str(path), originalTargetFrameworks=frameworks)
                    )
                )
            )
        )

    with (
        patch("synapse.core.watch.project._probe") as probe,
        patch("synapse.core.watch.project.which", return_value=str(dotnet)) as find,
    ):
        assert project_workspace(root) is None
        assets.write_text("{}")
        assert project_workspace(root) is None
        restore(root / "Other.csproj", "net11.0")
        assert project_workspace(root) is None
        restore(project, "net11.0", "net9.0")
        assert project_workspace(root) is None
        restore(project, "net11.0")
        for other in ("go.mod", "Cargo.toml", "Other.csproj"):
            (root / other).touch()
            assert project_workspace(root) is None
            (root / other).unlink()
        find.assert_not_called()
        probe.return_value = b'{"protocol":"old","provider":"fixture"}'
        assert project_workspace(root) is None
        probe.return_value = b'{"protocol":"synapse-roslyn/1","provider":"fixture"}'
        assert project_workspace(root) is None
        probe.return_value = b'{"protocol":"synapse-roslyn/2","provider":"fixture"}'
        host = project_workspace(root)
        assert host and host.path_languages == ("csharp",) and host.root == root
        probe.assert_called_with(dotnet, str(helper), "--info", cwd=helper.parent)
        initial, sources = host._inputs()
        flag = root / "obj" / "Choice.flag"
        flag.touch()
        enabled, captured = host._inputs()
        assert initial != enabled and sources == captured
        flag.write_bytes(b"ignored")
        assert host._inputs() == (enabled, sources)
        if os.name == "posix":
            flag.unlink()
            flag.symlink_to(tmp_path / "outside")
            assert host._inputs()[0] != enabled
            flag.unlink()
            flag.touch()
        flag.rename(root / flag.name)
        assert host._inputs()[0] not in (initial, enabled)
        (root / flag.name).unlink()
        assert host._inputs() == (initial, sources)


@pytest.mark.parametrize("filename", ["Directory.Build.props", "Directory.Build.targets"])
def test_csharp_build_rejects_settings_above_granted_root(tmp_path: Path, filename: str) -> None:
    root = tmp_path / "src/app"
    root.mkdir(parents=True)
    project = "App.csproj"
    restore = {"projectPath": str(root / project), "originalTargetFrameworks": ["net11.0"]}
    assets = json.dumps({"project": {"restore": restore}}).encode()
    (tmp_path / "Other.props").touch()
    (root / filename).touch()
    before = _restored_build(root, project, assets)
    inherited = tmp_path / filename
    inherited.touch()
    with pytest.raises(ValueError, match="outside workspace"):
        _restored_build(root, project, assets)
    inherited.unlink()
    assert _restored_build(root, project, assets) == before


def test_csharp_inventory_tracks_new_documents_and_optional_imports(tmp_path: Path) -> None:
    names = {
        "App.csproj",
        "Library/Library.csproj",
        "Library/Rules.targets",
        "obj/project.assets.json",
        "Library/obj/project.assets.json",
    }
    for name in names | {"bin/ignored.dll"}:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    assert set(_inputs(tmp_path, "App.csproj")) == names
    for new in ("Extra.props", "Library/Added.cs"):
        path = tmp_path / new
        path.write_text("test")
        assert set(_inputs(tmp_path, "App.csproj")) == names | {new}
        path.unlink()
        assert set(_inputs(tmp_path, "App.csproj")) == names


@pytest.mark.parametrize("manifest", ["tsconfig.json", "jsconfig.json"])
@pytest.mark.parametrize("managed", [False, True])
def test_typescript_selector_checks_host_and_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, managed: bool, manifest: str
) -> None:
    root = tmp_path / "module"
    root.mkdir()
    (root / manifest).write_text('{"extends":"./base.json"}')
    (root / "base.json").write_text("{}")
    (root / "main.ts").touch()
    (root / "view.tsx").touch()
    (root / "entry.js").touch()
    node = tmp_path / "node"
    node.touch()
    base = data_root() / "managed/typescript/v1" if managed else data_root()
    helper = base / "typescript/calls.cjs"
    helper.parent.mkdir(parents=True)
    helper.touch()
    package = helper.parent if managed else helper.parent / "node_modules/typescript"
    compiler = package / "lib/typescript.js"
    compiler.parent.mkdir(parents=True)
    monkeypatch.setenv(TRUST, str(root))
    with (
        patch("synapse.core.watch.project._probe") as probe,
        patch("synapse.core.watch.project.which", return_value=str(node)) as find,
    ):
        if managed:
            (base.parent / "active").write_bytes(b"v1")
            metadata = package / "package.json"
            for value in ("{", "[]", '{"name":"typescript","version":"0.0.0"}'):
                metadata.write_text(value)
                assert project_workspace(root) is None
            metadata.write_text('{"name":"typescript","version":"6.0.3"}')
            find.assert_not_called()
        assert project_workspace(root) is None
        compiler.touch()
        find.return_value = str(root / "node")
        assert project_workspace(root) is None
        find.return_value = str(node)
        other = root / "Cargo.toml"
        other.touch()
        assert project_workspace(root) is None
        other.unlink()
        probe.assert_not_called()
        probe.return_value = b"old"
        assert project_workspace(root) is None
        probe.return_value = b"synapse-typescript/1"
        assert project_workspace(root) is None
        probe.return_value = b"synapse-typescript/2"
        host = project_workspace(root)
        assert (
            host
            and host.path_languages == ("typescript", "tsx", "javascript")
            and host.root == root
        )
        assert probe.call_args.args == (node, str(helper), str(compiler), "--info")
        capture = json.loads(probe.call_args.kwargs["request"])
        assert capture["root"] == root.as_posix() and capture["version"] == "6.0.3"
        assert set(capture["sources"]) == {
            manifest,
            "base.json",
            "main.ts",
            "view.tsx",
            "entry.js",
        }
        (root / "lib").mkdir()
        (root / "lib/tsconfig.json").write_text("{}")
        assert project_workspace(root) is None
        probe.return_value = b"synapse-typescript/3"
        assert (project_workspace(root) is not None) == (manifest == "tsconfig.json")


@pytest.mark.parametrize(
    "extra",
    [
        "lib/tsconfig.json",
        "lib/jsconfig.json",
        "jsconfig.json",
        "a.cjs",
        "a.mjs",
        "a.jsx",
        "a.mts",
        "a.cts",
        "go.mod",
    ],
)
def test_typescript_rechecks_scope(tmp_path: Path, extra: str) -> None:
    manifest = "tsconfig.json"
    (tmp_path / manifest).write_text("{}")
    (tmp_path / "package.json").write_text("{}")
    (tmp_path / "base.json").write_text("{}")
    before = _inputs(tmp_path, manifest)
    assert set(before) == {manifest, "package.json", "base.json"}
    (tmp_path / "new.ts").touch()
    assert _inputs(tmp_path, manifest) == before | {"new.ts": b""}
    path = tmp_path / extra
    path.parent.mkdir(exist_ok=True)
    path.touch()
    with pytest.raises(ValueError):
        _inputs(tmp_path, manifest)


def test_typescript_snapshot_includes_package_and_nearer_candidates(tmp_path: Path) -> None:
    config = "tsconfig.json"
    (tmp_path / config).write_text("{}")
    (tmp_path / "package.json").write_text("{}")
    root = tmp_path / "node_modules/demo"
    root.mkdir(parents=True)
    for name in (
        "package.json",
        "jsconfig.json",
        "index.d.mts",
        "index.d.cts",
        "index.js",
        "README",
    ):
        (root / name).write_text(name)
    original = _inputs(tmp_path, config)
    assert {k: v for k, v in original.items() if k.startswith("node_modules/")} == {
        f"node_modules/demo/{p.name}": p.name.encode() for p in root.iterdir()
    }
    nearer = tmp_path / "src/node_modules/demo/index.d.ts"
    nearer.parent.mkdir(parents=True)
    nearer.write_bytes(b"first")
    assert _inputs(tmp_path, config) == original | {"src/node_modules/demo/index.d.ts": b"first"}
    nearer.write_bytes(b"other")
    assert _inputs(tmp_path, config)["src/node_modules/demo/index.d.ts"] == b"other"
    nearer.unlink()
    assert _inputs(tmp_path, config) == original


@pytest.mark.skipif(os.name == "nt", reason="Requires symlinks")
def test_typescript_package_links_are_not_followed(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    packages = root / "node_modules"
    packages.mkdir(parents=True)
    (root / "tsconfig.json").write_text("{}")
    (root / "package.json").write_text("{}")
    outside = tmp_path / "outside"
    outside.mkdir()
    (packages / "demo").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="Unsupported linked"):
        _inputs(root, "tsconfig.json")


@pytest.mark.parametrize(
    ("manifest", "suffix"),
    [
        ("tsconfig.json", ".ts"),
        ("pyrightconfig.json", ".py"),
        ("tsconfig.json", "/node_modules/pkg/data.bin"),
    ],
)
def test_rejects_large_input(tmp_path: Path, manifest: str, suffix: str) -> None:
    root = tmp_path / "project"
    root.mkdir()
    (root / manifest).write_text("{}")
    big = root / ("large" + suffix)
    big.parent.mkdir(parents=True, exist_ok=True)
    with big.open("wb") as stream:
        stream.truncate(8 * 1024 * 1024)
    with pytest.raises(ValueError, match="capture limit"):
        _inputs(root, manifest)


@pytest.mark.skipif(os.name == "nt", reason="Requires symlinks")
@pytest.mark.parametrize("manifest", ["tsconfig.json", "pyrightconfig.json"])
def test_rejects_external_directory(tmp_path: Path, manifest: str) -> None:
    root = tmp_path / "project"
    root.mkdir()
    (root / manifest).write_text("{}")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "main.ts").touch()
    (root / "lib").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="Unsupported"):
        _inputs(root, manifest)


@pytest.mark.parametrize("managed", [False, True])
def test_pyright_selection_uses_host_interpreter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, managed: bool
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    manifest = root / "pyrightconfig.json"
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    config = dict(pythonVersion=version)
    manifest.write_text(json.dumps(config))
    (root / "app.py").touch()
    node = tmp_path / "node"
    node.touch()
    package = tool_directory("python", "pyright", managed)
    (package / "dist").mkdir(parents=True)
    for name in ("index.js", "langserver.index.js", "dist/pyright-langserver.js"):
        (package / name).touch()
    metadata = package / "package.json"
    monkeypatch.setenv(TRUST, str(root))
    with (
        patch("synapse.core.watch.project._probe") as probe,
        patch("synapse.core.watch.project.which", return_value=str(node)),
    ):
        assert project_workspace(root) is None
        metadata.write_text('{"name":"pyright","version":"old"}')
        assert project_workspace(root) is None
        metadata.write_text('{"name":"pyright","version":"1.1.414"}')
        for change in (
            dict(venv=".venv"),
            dict(extends="../other.json"),
            dict(extraPaths=["../"]),
            dict(stubPath="types"),
            dict(pythonVersion="2.7"),
            dict(typeCheckingMode="off"),
        ):
            manifest.write_text(json.dumps(config | change))
            assert project_workspace(root) is None
        manifest.write_text(json.dumps(config))
        with patch.object(sys, "executable", str(root / "app.py")):
            assert project_workspace(root) is None
        probe.assert_not_called()
        probe.return_value = b"pyright 1.1.413"
        assert project_workspace(root) is None
        probe.return_value = b"pyright 1.1.414\n"
        host = project_workspace(root)
        assert host and host.path_languages == ("python",) and host.root == root
        assert probe.call_args.args == (node, str(package / "index.js"), "--version")
        assert probe.call_args.kwargs == {"cwd": package}


@pytest.mark.parametrize(
    "extra",
    [
        ".venv",
        "other/pyvenv.cfg",
        "nested/pyrightconfig.json",
        "tsconfig.json",
        "a.pth",
        "native.so",
        "native.pyd",
    ],
)
def test_python_capture_rechecks_environment(tmp_path: Path, extra: str) -> None:
    manifest = "pyrightconfig.json"
    (tmp_path / manifest).write_text("{}")
    with pytest.raises(ValueError, match="Missing"):
        _inputs(tmp_path, manifest)
    for name in ("app.py", "README.md", "__pycache__/old.py", ".git/blob.py", "lib/__init__.py"):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.touch()
    before = _inputs(tmp_path, manifest)
    assert set(before) == {manifest, "app.py", "lib/__init__.py"}
    (tmp_path / "lib/module.pyi").touch()
    assert _inputs(tmp_path, manifest) == before | {"lib/module.pyi": b""}
    path = tmp_path / extra
    path.parent.mkdir(exist_ok=True)
    if extra == ".venv":
        path.mkdir()
    else:
        path.touch()
    with pytest.raises(ValueError):
        _inputs(tmp_path, manifest)


def test_go_work_requires_explicit_approval_and_updated_helper(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path.resolve() / "workspace"
    root.mkdir()
    (root / "go.work").write_text("go 1.24.0\nuse ./api\n")
    (root / "api").mkdir()
    (root / "api/go.mod").write_text("module example.org/api\n")
    (root / "go.work.sum").touch()
    helper = data_root() / "bin" / ("synapse-go.exe" if os.name == "nt" else "synapse-go")
    helper.parent.mkdir(parents=True, exist_ok=True)
    helper.touch()
    with patch("synapse.core.watch.project._probe") as probe:
        monkeypatch.delenv(TRUST, raising=False)
        assert approved_workspace(root, ("go.work",)) is None
        monkeypatch.setenv(TRUST, str(root))
        assert project_workspace(root) is None
        probe.assert_not_called()
        info = dict(Protocol="synapse-go/1", Compiler="go1.26", GOOS="linux", GOARCH="amd64")
        probe.return_value = json.dumps(info).encode()
        old = approved_workspace(root, ("go.work",))
        assert old and old.owners["go"] is None
        probe.return_value = json.dumps(dict(info, Workspace=True)).encode()
        current = approved_workspace(root, ("go.work",))
        assert current and current.owners["go"] is not None
    assert set(_inputs(root, "go.work", paired=True)) == {"go.work", "go.work.sum", "api/go.mod"}
    (root / "tsconfig.json").touch()
    assert _manifest(root) == "tsconfig.json"
    assert _manifest(root, only="go.work") == "go.work"
    (root / "tsconfig.json").unlink()
    (root / "go.mod").touch()
    assert _manifest(root) == "go.mod"
    assert "go.work" not in _inputs(root, "go.mod")
    with pytest.raises(ValueError):
        _inputs(root, "go.work", paired=True)


def test_stage_go_sdk_checks_compiler_without_opening_a_project(tmp_path: Path) -> None:
    from synapse.core.watch import stage_go_sdk

    sdk = tmp_path / "host sdk"
    suffix = ".exe" if os.name == "nt" else ""
    go = sdk / "bin" / ("go" + suffix)
    compiler = sdk / "pkg/tool/linux_amd64" / ("compile" + suffix)
    helper = tmp_path / "bundle" / ("synapse-go" + suffix)
    for path in (go, compiler, sdk / "src/runtime/runtime.go", helper):
        path.parent.mkdir(parents=True)
        path.touch(mode=0o700)
    info = b'{"Protocol":"synapse-go/1","GOOS":"linux","GOARCH":"amd64","Compiler":"go1.26"}'
    identity = b'{"GOHOSTOS":"linux","GOHOSTARCH":"amd64","GOVERSION":"go1.25"}'
    with (
        patch("synapse.core.watch.project.which", return_value=str(go)),
        patch(
            "synapse.core.watch.project._probe", side_effect=[str(sdk).encode(), info, identity]
        ) as probe,
        pytest.raises(ValueError, match="compiler"),
    ):
        stage_go_sdk(helper)
    discover, describe, verify = probe.call_args_list
    assert discover.args == (go, "env", "GOROOT")
    assert discover.kwargs["env"]["GOTOOLCHAIN"] == "local"
    assert describe.args == (helper, "--info")
    assert verify.args == (go, "env", "-json", "GOHOSTOS", "GOHOSTARCH", "GOVERSION")
    assert all(call.kwargs["cwd"] == helper.parent for call in probe.call_args_list)
