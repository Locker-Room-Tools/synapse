"""Host trust and project discovery do not require an installed analyzer."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.core.watch import project_workspace
from synapse.core.watch.project import _inputs, _manifest
from synapse.core.workspace import data_root

TRUST = "SYNAPSE_TRUSTED_WORKSPACE"


def test_only_exact_host_root_and_external_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "module"
    root.mkdir()
    module = root / "go.mod"
    module.write_text("module local")
    helper = data_root() / "bin" / ("synapse-go.exe" if os.name == "nt" else "synapse-go")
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
        select.assert_called_once_with(root, fixed, data_root() / "scip", managed=False)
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
        select.assert_called_once_with(root, slot / name, slot / "scip", managed=True)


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


def test_csharp_startup_requires_a_single_restored_project_and_matching_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    assets = root / "obj/project.assets.json"
    assets.parent.mkdir(parents=True)
    project = root / "App.csproj"
    project.touch()
    helper = data_root() / "roslyn/RoslynProject.dll"
    helper.parent.mkdir(parents=True)
    helper.touch()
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
        host = project_workspace(root)
        assert host and host.path_languages == ("csharp",) and host.root == root
        probe.assert_called_with(dotnet, str(helper), "--info", cwd=helper.parent)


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


@pytest.mark.parametrize("managed", [False, True])
def test_typescript_selector_checks_host_and_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, managed: bool
) -> None:
    root = tmp_path / "module"
    root.mkdir()
    (root / "tsconfig.json").write_text('{"extends":"./base.json"}')
    (root / "base.json").write_text("{}")
    (root / "main.ts").touch()
    (root / "view.tsx").touch()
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
        assert host and host.path_languages == ("typescript", "tsx") and host.root == root
        assert probe.call_args.args == (node, str(helper), str(compiler), "--info")
        capture = json.loads(probe.call_args.kwargs["request"])
        assert capture["root"] == root.as_posix() and capture["version"] == "6.0.3"
        assert set(capture["sources"]) == {"tsconfig.json", "base.json", "main.ts", "view.tsx"}


@pytest.mark.parametrize(
    "extra",
    [
        "lib/tsconfig.json",
        "jsconfig.json",
        "a.js",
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
    for name in ("package.json", "index.d.mts", "index.d.cts", "index.js", "README"):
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


def test_pyright_selection_uses_host_interpreter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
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
    package = data_root() / "pyright"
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
