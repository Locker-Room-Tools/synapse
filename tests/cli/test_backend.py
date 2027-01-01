import json
import os
import subprocess
import tomllib
from hashlib import sha256
from pathlib import Path

import pytest

from synapse.cli.main import main
from synapse.core.workspace import data_root


@pytest.mark.parametrize("home", ["", "relative", "missing"])
def test_java_requires_a_trusted_jdk(
    home: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("JAVA_HOME", str(tmp_path / home) if home == "missing" else home)
    assert main(["backend", "install", "java"]) == 2
    output = capsys.readouterr()
    assert "JAVA_HOME" in output.err and not output.out
    assert not (data_root() / "backends").exists()


def test_failed_build_preserves_helper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:

    def fail(*args: object, **kwargs: object) -> None:
        raise subprocess.CalledProcessError(1, "javac")

    suffix = ".exe" if os.name == "nt" else ""
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("java", "javac"):
        tool = tools / (name + suffix)
        tool.touch(mode=0o700)
    monkeypatch.setenv("JAVA_HOME", str(tmp_path))
    monkeypatch.setattr(subprocess, "run", fail)
    helper = data_root() / "backends/java/SynapseJavac.class"
    helper.parent.mkdir(parents=True)
    helper.write_bytes(b"previous")
    assert main(["backend", "install", "java"]) == 2
    assert "javac" in capsys.readouterr().err
    assert helper.read_bytes() == b"previous"


def test_list_covers_registry_without_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from synapse.core.languages import LANGUAGES

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    monkeypatch.setattr("synapse.cli.backend.missing_grammars", lambda: ("swift",))
    assert main(["backend", "list"]) == 0
    text = capsys.readouterr().out
    detected = text.split("Grammar detected: ")[1].splitlines()[0].split(", ")
    assert set(detected) == set(LANGUAGES) - {"swift"}
    assert "Grammar missing: swift\n" in text and "synapse grammars install" in text
    assert "SYNAPSE_TRUSTED_WORKSPACE is unset" in text
    assert "node on PATH=missing" in text and "synapse backend install java" in text
    assert "sourcekit-lsp on PATH=missing" in text and "--swift-sourcekit-lsp" in text
    assert "saved definitions only" in text and "--kotlin-caller" in text
    assert "verified call paths" in text and "--java-source-dir" in text
    assert not list(tmp_path.iterdir())


def test_list_never_probes_or_activates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from unittest.mock import patch

    root = tmp_path / "project"
    root.mkdir()
    (root / "go.mod").write_text("module example.test/app\n")
    monkeypatch.chdir(root)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    monkeypatch.setenv("JAVA_HOME", str(tmp_path))
    tools = tmp_path / "bin"
    tools.mkdir()
    monkeypatch.setenv("PATH", str(tools))
    suffix = ".exe" if os.name == "nt" else ""
    for name in ("java", "javac", "sourcekit-lsp", "node"):
        (tools / (name + suffix)).touch(mode=0o700)
    data = data_root()
    slot = data / "managed/go/v2"
    slot.mkdir(parents=True)
    (slot.parent / "active").write_bytes(b"v2")
    (slot / ("synapse-go" + suffix)).touch(mode=0o700)
    for name in ("backends/java/SynapseJavac.class", "typescript/calls.cjs"):
        (data / name).parent.mkdir(parents=True)
        (data / name).touch()
    before = set(tmp_path.rglob("*"))
    with (
        patch("subprocess.Popen", side_effect=AssertionError),
        patch("socket.socket.connect", side_effect=AssertionError),
        patch("synapse.core.languages.grammar_install.prefetch", side_effect=AssertionError),
    ):
        assert main(["backend", "list"]) == 0
    text = capsys.readouterr().out.replace("\\", "/")
    assert "set, unchecked" in text and "readiness untested" in text
    assert f"managed/go/v2/synapse-go{suffix}=found" in text
    assert "JAVA_HOME java + javac=found" in text and "SynapseJavac.class=found" in text
    assert ("sourcekit-lsp on PATH=found" in text) == (os.name == "posix")
    if os.name == "posix":
        assert str(tools / "sourcekit-lsp") in text
    assert "Install LLVM with clangd" in text
    assert 'mode="definition"' in text and "JAVA_HOME java=found" in text
    assert "typescript/calls.cjs=found, typescript.js=missing" in text
    assert set(tmp_path.rglob("*")) == before
    assert (root / "go.mod").read_text() == "module example.test/app\n"


def test_list_invalid_selection_does_not_fall_back(
    capsys: pytest.CaptureFixture[str],
) -> None:
    data = data_root()
    (data / "managed/python").mkdir(parents=True)
    (data / "managed/python/active").write_bytes(b"v1\n")
    (data / "pyright").mkdir()
    (data / "pyright/langserver.index.js").touch()
    assert main(["backend", "list"]) == 0
    text = capsys.readouterr().out
    assert "invalid tool selection: check managed/python/active" in text
    assert "langserver.index.js=found" not in text
    assert "Swift (SourceKit-LSP)" in text


@pytest.mark.parametrize(
    ("language", "expected", "excluded"),
    [
        ("java", ('mode="definition"', 'mode="path"', "--java-source-dir"), "embedding host"),
        ("swift", ('mode="definition"', "--swift-sourcekit-lsp"), 'mode="path"'),
        (
            "kotlin",
            (
                "--kotlin-source",
                "--kotlin-caller",
                "backend install kotlin",
                'mode="path"',
                'mode="definition"',
            ),
            "--java-helper",
        ),
        (
            "javascript",
            ("tsconfig.json", "jsconfig.json", "allowJs", "checkJs", 'mode="definition"'),
            "go.mod",
        ),
        ("tsx", ("tsconfig.json", 'mode="path"', 'mode="definition"'), "go.mod"),
        ("go", ("go.mod", 'mode="path"', 'mode="definition"'), "tsconfig.json"),
        ("python", ("pyrightconfig.json", 'mode="path"', 'mode="definition"'), "tsconfig.json"),
        ("rust", ("Cargo.toml", 'mode="path"', 'mode="definition"'), "go.mod"),
        (
            "csharp",
            ("*.csproj", "--approve-manifest Api/Api.csproj", 'mode="path"', 'mode="definition"'),
            "Cargo.toml",
        ),
        ("ruby", ("Structural navigation only",), "Semantic backends"),
        ("c", ('mode="definition"', "--clangd PATH", "--clang-source FILE"), 'mode="path"'),
        ("cpp", ('mode="definition"', "--clangd PATH", "--clang-source FILE"), 'mode="path"'),
        ("dart", ('mode="definition"', "--dart PATH", "--dart-source FILE"), 'mode="path"'),
        (
            "lua",
            ('mode="definition"', "--lua-ls PATH", "--lua-source FILE", "--mcp-config AGENT"),
            'mode="path"',
        ),
        ("php", ('mode="definition"', "--phpantom PATH", "--php-source FILE"), 'mode="path"'),
    ],
)
def test_language_setup(
    language: str,
    expected: tuple[str, ...],
    excluded: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("synapse.cli.backend.missing_grammars", lambda: ("luau",))

    def check_tool(tool: str) -> bool:
        assert tool in {
            "go": ("go",),
            "python": ("node",),
            "rust": ("cargo", "rustc", "node"),
            "csharp": ("dotnet",),
            "tsx": ("node",),
            "javascript": ("node",),
            "kotlin": ("kotlinc",),
            "dart": ("dart",),
            "lua": ("lua-language-server",),
            "php": ("phpantom_lsp",),
            "c": ("clangd",),
            "cpp": ("clangd",),
        }.get(language, ())
        return False

    monkeypatch.setattr("synapse.cli.backend._tool", check_tool)
    assert main(["backend", "list", language]) == 0
    text = capsys.readouterr().out
    assert f"Grammar detected: {language}\n" in text
    assert "grammars install" not in text
    assert all(value in text for value in expected)
    if language in {"java", "kotlin"}:
        assert "explicit source flags on synapse serve" in text
        assert "synapse trust DIR" in text
    assert excluded not in text


def test_unknown_language() -> None:
    with pytest.raises(SystemExit) as error:
        main(["backend", "list", "typo"])
    assert error.value.code == 2


def test_typescript_install_switches_only_after_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from unittest.mock import Mock

    package = tmp_path.resolve() / "ts"
    (package / "lib").mkdir(parents=True)
    metadata = package / "package.json"
    metadata.write_text('{"name":"typescript","version":"5.0.0"}')
    (package / "lib/typescript.js").touch()
    store = data_root() / "managed/typescript"
    (store / "v1").mkdir(parents=True)
    previous = store / "v1/keep"
    previous.write_bytes(b"old")
    pointer = store / "active"
    pointer.write_bytes(b"v1")
    helper = tmp_path / "calls.cjs"
    helper.write_bytes(b"bundled")
    dist = Mock()
    dist.locate_file.return_value = helper
    monkeypatch.setattr("synapse.cli.backend.distribution", Mock(return_value=dist))
    monkeypatch.setattr("shutil.which", lambda name: str(tmp_path / name))
    run = Mock(side_effect=subprocess.TimeoutExpired("node", 30))
    monkeypatch.setattr(subprocess, "run", run)
    args = ["backend", "install", "typescript", "--package", str(package)]
    assert main(args) == 2
    assert "complete TypeScript package" in capsys.readouterr().err
    (package / "lib/lib.d.ts").touch()
    assert main(args) == 2
    assert "Expected TypeScript" in capsys.readouterr().err
    run.assert_not_called()
    metadata.write_text('{"name":"typescript","version":"6.0.3"}')
    project = tmp_path.resolve() / "project"
    project.mkdir()
    (project / "go.mod").touch()
    setup = [*args, "--workspace", str(project), "--mcp-config", "claude-code"]
    for invalid in (setup, setup[:-2], [*args, "--mcp-config", "claude-code"]):
        assert main(invalid) == 2
        assert not capsys.readouterr().out
    (project / "tsconfig.json").touch()
    (project / "jsconfig.json").touch()
    assert main(setup) == 2
    assert not capsys.readouterr().out
    run.assert_not_called()
    (project / "jsconfig.json").unlink()
    for overlapping in (tmp_path.resolve(), store / "project"):
        overlapping.mkdir(exist_ok=True)
        (overlapping / "tsconfig.json").touch()
        assert main([*args, "--workspace", str(overlapping), "--mcp-config", "codex"]) == 2
        error = capsys.readouterr()
        assert not error.out and "overlap" in error.err
    run.assert_not_called()
    assert pointer.read_bytes() == b"v1"
    assert main(setup) == 2
    failure = capsys.readouterr()
    assert not failure.out
    assert "synapse backend list typescript --workspace ." in failure.err
    run.assert_called_once()
    assert pointer.read_bytes() == b"v1"
    assert not (store / "v2").exists()
    run.side_effect = None
    run.return_value.stdout = b'{"version":"6.0.3","calls":[{}]}'
    assert main(setup) == 0
    config = capsys.readouterr().out
    assert main(["backend", "list", "typescript", *setup[len(args) :]]) == 0
    assert config == capsys.readouterr().out
    entry = json.loads(config)["mcpServers"]["synapse"]
    assert entry["args"][-2:] == ["--approve-manifest", "tsconfig.json"]
    assert "go.mod" not in config and "SYNAPSE_TRUSTED_WORKSPACE" not in config
    assert pointer.read_bytes() == b"v2"
    assert (store / "v2/typescript/calls.cjs").read_bytes() == b"bundled"
    assert not (package / "calls.cjs").exists()
    assert main(["backend", "list", "tsx"]) == 0
    assert "managed/typescript/v2/typescript/calls.cjs=found" in capsys.readouterr().out.replace(
        "\\", "/"
    )
    assert main(setup) == 0
    assert capsys.readouterr().out == config
    assert main(args) == 0
    assert Path(capsys.readouterr().out.strip()) == store / "v2/typescript/calls.cjs"
    helper.write_bytes(b"changed")
    assert main(args) == 2
    assert "No free slot" in capsys.readouterr().err
    assert (store / "v2/typescript/calls.cjs").read_bytes() == b"bundled"
    assert previous.read_bytes() == b"old"
    assert pointer.read_bytes() == b"v2"


def test_typescript_requires_explicit_local_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    args = ["backend", "install", "typescript", "--package"]
    assert main([*args, "relative"]) == 2
    assert "absolute path" in capsys.readouterr().err
    assert main([*args, str(tmp_path)]) == 2
    assert "Node.js" in capsys.readouterr().err
    assert not (data_root() / "managed").exists()


def test_kotlin_listing_skips_build_for_existing_plugin(capsys: pytest.CaptureFixture[str]) -> None:
    plugin = data_root() / "backends/kotlin/synapse-kotlin.jar"
    plugin.parent.mkdir(parents=True)
    plugin.touch()
    assert main(["backend", "list", "kotlin"]) == 0
    out = capsys.readouterr().out
    assert "Build with synapse backend install kotlin" not in out
    assert "For automatic setup" in out and "--kotlin-source" in out


def test_kotlin_install_requires_external_toolchain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KOTLIN_HOME", raising=False)
    assert main(["backend", "install", "kotlin"]) == 2
    assert not (data_root() / "backends/kotlin").exists()


def test_workspace_inventory_is_passive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from unittest.mock import patch

    root = tmp_path.resolve() / "project"
    root.mkdir()
    (root / "go.mod").touch()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root.parent))
    args = ["backend", "list", "go", "--workspace", str(root)]
    with (
        patch("subprocess.Popen", side_effect=AssertionError),
        patch("socket.socket.connect", side_effect=AssertionError),
    ):
        assert main(args) == 0
    text = capsys.readouterr().out
    assert "Trust: mismatch" in text and "Manifest: 'go.mod'" in text
    assert "not verified" in text and "set, unchecked" not in text
    assert os.environ["SYNAPSE_TRUSTED_WORKSPACE"] == str(root.parent)
    assert list(root.iterdir()) == [root / "go.mod"]

    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    assert main(args) == 0
    assert "Trust: exact match" in capsys.readouterr().out
    (root / "tsconfig.json").touch()
    assert main(args) == 0
    text = capsys.readouterr().out
    assert "Multiple" in text and "--approve-manifest go.mod" in text
    assert "--approve-manifest tsconfig.json" not in text


def test_rust_typescript_inventory(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("Cargo.toml", "tsconfig.json"):
        (tmp_path / name).touch()
    args = ["backend", "list", "rust", "--workspace", str(tmp_path)]
    assert main(args) == 0
    text = capsys.readouterr().out
    assert (
        "--approve-manifest Cargo.toml" in text and "--approve-manifest tsconfig.json" not in text
    )
    assert "Cargo.lock missing" in text
    (tmp_path / "Cargo.lock").touch()
    assert main(args) == 0
    assert "Cargo.lock missing" not in capsys.readouterr().out


def test_multiple_backend_hint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["backend", "list", "--workspace", str(tmp_path)]
    names = ("go.mod", "jsconfig.json", "pyrightconfig.json")
    for name in names:
        (tmp_path / name).touch()
    assert main(args) == 0
    assert " ".join(f"--approve-manifest {name}" for name in names) in capsys.readouterr().out
    (tmp_path / "tsconfig.json").touch()
    assert main(args) == 0
    text = capsys.readouterr().out
    assert "--approve-manifest jsconfig.json" not in text
    assert "Next: Choose one root manifest" in text
    assert text.count("Next: ") == 5


def test_workspace_inventory_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path.resolve()
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    args = ["--workspace", str(root)]
    assert main(["backend", "list", "go", *args]) == 0
    text = capsys.readouterr().out
    assert "Trust: unset" in text and "No supported root manifest" in text
    (root / "jsconfig.json").touch()
    assert main(["backend", "list", "javascript", *args]) == 0
    assert "Manifest: 'jsconfig.json'" in capsys.readouterr().out
    assert main(["backend", "list", "go", *args]) == 0
    assert "does not select go" in capsys.readouterr().out
    assert main(["backend", "list", "java", *args]) == 0
    assert "explicit" in capsys.readouterr().out
    assert main(["backend", "list", "--workspace", str(root / "absent")]) == 2
    assert "workspace directory" in capsys.readouterr().err


def test_workspace_rejects_linked_manifest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    real = tmp_path / "other"
    real.touch()
    try:
        (tmp_path / "go.mod").symlink_to(real)
    except OSError:
        pytest.skip("symlinks unavailable")
    assert main(["backend", "list", "go", "--workspace", str(tmp_path)]) == 0
    text = capsys.readouterr().out
    assert "Symlink rejected" in text
    assert "Next: Use a regular, unlinked root manifest" in text
    assert main(["backend", "list", "--workspace", str(tmp_path), "--mcp-config", "codex"]) == 2
    assert not capsys.readouterr().out


def test_workspace_rust_lockfile(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "Cargo.toml").touch()
    args = ["backend", "list", "rust", "--workspace", str(tmp_path)]
    assert main(args) == 0
    assert "Cargo.lock missing" in capsys.readouterr().out
    (tmp_path / "Cargo.lock").touch()
    assert main(args) == 0
    assert "Cargo.lock missing" not in capsys.readouterr().out


def _preview_args(agent: str, text: str) -> list[str]:
    if agent == "codex":
        return list(tomllib.loads(text)["mcp_servers"]["synapse"]["args"])
    if agent == "opencode":
        return list(json.loads(text)["mcp"]["synapse"]["command"][1:])
    return list(json.loads(text)["mcpServers"]["synapse"]["args"])


@pytest.mark.parametrize("agent", ["claude-code", "opencode", "codex"])
def test_manifest_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, agent: str
) -> None:
    from unittest.mock import patch

    root = tmp_path.resolve() / "two projects 🚀"
    root.mkdir()
    for name in ("go.work", "tsconfig.json"):
        (root / name).touch()
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    args = ["--workspace", str(root), "--mcp-config", agent]
    with (
        patch("subprocess.Popen", side_effect=AssertionError),
        patch("socket.socket.connect", side_effect=AssertionError),
    ):
        assert main(["backend", "list", *args]) == 0
    text = capsys.readouterr().out
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in text
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in os.environ
    argv = _preview_args(agent, text)
    assert argv == [
        "-m",
        "synapse",
        "serve",
        "--workspace",
        str(root),
        "--approve-manifest",
        "go.work",
        "--approve-manifest",
        "tsconfig.json",
    ]
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
    ):
        assert main(argv[2:]) == 0
        assert run.call_args.kwargs["approved_manifests"] == ("go.work", "tsconfig.json")
    assert main(["backend", "list", "javascript", *args]) == 0
    config = capsys.readouterr().out
    assert "go.work" not in config and "tsconfig.json" in config
    assert sorted(p.name for p in root.iterdir()) == ["go.work", "tsconfig.json"]


def test_manifest_config_rejects_ambiguous_or_missing_inputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["backend", "list", "--mcp-config", "codex"]
    assert main(args) == 2
    args.extend(["--workspace", str(tmp_path)])
    assert main(args) == 2
    unsafe = tmp_path / "-bad.csproj"
    unsafe.touch()
    assert main(args) == 2
    unsafe.unlink()
    for name in ("go.mod", "go.work"):
        (tmp_path / name).touch()
    assert main(args) == 2
    assert not capsys.readouterr().out


@pytest.mark.parametrize(
    ("language", "manifest", "tool", "helper"),
    [
        ("csharp", "Demo.csproj", "dotnet", "RoslynProject.dll"),
        ("go", "go.mod", "go", "synapse-go"),
        ("python", "pyrightconfig.json", "node", "Pyright server"),
        ("rust", "Cargo.toml", "cargo", "rust-analyzer"),
        ("javascript", "jsconfig.json", "node", "backend install typescript"),
        ("tsx", "tsconfig.json", "node", "backend install typescript"),
    ],
)
def test_project_next_step(
    language: str,
    manifest: str,
    tool: str,
    helper: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path.resolve() / "project"
    root.mkdir()
    args = ["backend", "list", language, "--workspace", str(root)]

    def next_step() -> str:
        assert main(args) == 0
        output = capsys.readouterr().out
        assert output.count("Next: ") == 1
        return output.split("Next: ")[1].splitlines()[0]

    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    monkeypatch.setenv("PATH", str(root))
    assert "workspace root" in next_step()
    (root / manifest).touch()
    if language == "csharp":
        assert "dotnet restore" in next_step()
        assert not (root / "obj").exists()
        (root / "obj").mkdir()
        (root / "obj/project.assets.json").touch()
    if language == "rust":
        assert "Cargo.lock" in next_step()
        (root / "Cargo.lock").touch()
    assert f"PATH: {tool}" in next_step()
    monkeypatch.setattr("shutil.which", lambda name: str(tmp_path / name))
    assert helper in next_step()


def test_files_alone_do_not_verify_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from unittest.mock import patch

    root = tmp_path.resolve() / "project"
    root.mkdir()
    (root / "go.mod").touch()
    helper = data_root() / "bin" / ("synapse-go.exe" if os.name == "nt" else "synapse-go")
    helper.parent.mkdir(parents=True)
    helper.touch(mode=0o700)
    monkeypatch.setattr("shutil.which", lambda name: str(tmp_path / name))
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    args = ["backend", "list", "go", "--workspace", str(root)]
    assert main(args) == 0
    assert "Next: Run synapse trust DIR" in capsys.readouterr().out
    monkeypatch.setattr("synapse.core.trust.persistent_trust", lambda path: path == root)
    assert main(args) == 0
    saved = capsys.readouterr().out
    assert "Trust: saved" in saved and "Next: Run synapse trust" not in saved
    for grant in ("", str(root.parent)):
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", grant)
        assert main(args) == 0
        assert "Next: Review SYNAPSE_TRUSTED_WORKSPACE" in capsys.readouterr().out
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    with patch("subprocess.Popen", side_effect=AssertionError):
        assert main(args) == 0
    output = capsys.readouterr().out
    assert "Backend not verified" in output
    step = output.split("Next: ")[1].splitlines()[0]
    assert 'synapse_inspect mode="path"' in step
    assert 'status="found"' in step and 'coverage.scope="verified-backend-calls"' in step
    (root / "tsconfig.json").touch()
    helper.unlink()
    assert main(args) == 0
    assert "Next: Run synapse backend install go" in capsys.readouterr().out
    helper.touch(mode=0o700)
    (root / "go.mod").rename(root / "go.work")
    assert main(args) == 0
    assert (
        "--approve-manifest go.work" in capsys.readouterr().out.split("Next: ")[1].splitlines()[0]
    )


@pytest.mark.skipif(os.name != "posix", reason="POSIX LuaLS")
@pytest.mark.parametrize("agent", ["claude-code", "opencode", "codex"])
def test_lua_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, agent: str
) -> None:
    from unittest.mock import patch

    root = tmp_path.resolve() / "two projects"
    (root / "cli").mkdir(parents=True)
    (root / "cli/order.lua").touch()
    (root / "-rates.lua").touch()
    (root / "go.mod").touch()
    binary = tmp_path.resolve() / "lua server"
    binary.touch(mode=0o700)
    workspace = ["--workspace", str(root)]
    preview = ["--mcp-config", agent]
    lua = ["--lua-ls", str(binary), "--lua-source=cli/order.lua", "--lua-source=-rates.lua"]
    command = ["backend", "list", "lua", *workspace]
    args = [*command, *preview, *lua]
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    assert main(args) == 2
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in os.environ
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    for path in (root / "missing", root / "-rates.lua"):
        assert main(["backend", "list", "lua", "--workspace", str(path), *preview, *lua]) == 2
        result = capsys.readouterr()
        assert "Cannot read workspace directory" in result.err and not result.out
    for bad in (
        command + preview,
        command + lua,
        ["backend", "list", "go", *workspace, *preview, *lua],
        args + ["--lua-source", "../bad.lua"],
        args + ["--lua-source", "missing.lua"],
    ):
        assert main(bad) == 2
    assert not capsys.readouterr().out
    with patch("synapse.core.languages.grammars.downloaded_languages", return_value=[]):
        from synapse.core.languages import get_installed_language

        get_installed_language.cache_clear()
        assert main(args) == 2
        result = capsys.readouterr()
        assert "synapse grammars install" in result.err and not result.out
    with patch("subprocess.Popen", side_effect=AssertionError):
        assert main(args) == 0
    text = capsys.readouterr().out
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in text
    argv = _preview_args(agent, text)
    assert argv == ["-m", "synapse", "serve", *workspace, *lua]
    with patch("synapse.cli.main.run") as run:
        assert main(argv[2:]) == 0
        assert list(run.call_args.kwargs["lua"].files) == ["cli/order.lua", "-rates.lua"]


@pytest.mark.parametrize(
    ("agent", "binary"), [("codex", "codex"), ("claude-code", "claude"), ("opencode", "opencode")]
)
def test_backend_start_scopes_go_trust_to_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    agent: str,
    binary: str,
) -> None:
    root = tmp_path / "project with spaces"
    root.mkdir()
    (root / "go.mod").touch()
    tools = data_root() / "bin"
    tools.mkdir(parents=True)
    suffix = ".exe" if os.name == "nt" else ""
    client = tools / (binary + suffix)
    for name in (binary, "go", "synapse-go"):
        path = tools / (name + suffix)
        path.touch(mode=0o755)
    monkeypatch.setenv("PATH", str(tools))
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    monkeypatch.setenv("SYNAPSE_CSHARP_PROJECT", "old/Old.csproj")
    launches: list[str] = []

    def launch(
        command: list[str], *, cwd: Path, env: dict[str, str], check: bool
    ) -> subprocess.CompletedProcess[str]:
        assert list(map(Path, command)) == [client] and cwd == root
        assert env["PATH"] == str(tools) and not check
        assert "SYNAPSE_CSHARP_PROJECT" not in env
        launches.append(env["SYNAPSE_TRUSTED_WORKSPACE"])
        return subprocess.CompletedProcess(command, 7)

    monkeypatch.setattr(subprocess, "run", launch)
    args = ["backend", "start", agent, "--workspace", str(root)]
    assert main(args) == 0
    preview = capsys.readouterr().out
    assert str(root) in preview and str(client).lower() in preview.lower() and "--trust" in preview
    assert not launches
    assert main([*args, "--trust"]) == 7
    assert launches == [str(root)]
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in os.environ
    assert list(root.iterdir()) == [root / "go.mod"]


def test_backend_start_refuses_incomplete_or_ambiguous_setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    manifest = root / "go.mod"
    manifest.touch()
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected launch"))
    args = ["backend", "start", "codex", "--workspace", str(root), "--trust"]
    assert main(args) == 2
    assert "synapse-go" in capsys.readouterr().err
    pointer = data_root() / "managed/go/active"
    pointer.parent.mkdir(parents=True)
    pointer.write_bytes(b"v1")
    assert main(args) == 2
    assert "managed/go/active" in capsys.readouterr().err
    (root / "tsconfig.json").touch()
    assert main(args) == 2
    assert "go.mod" in capsys.readouterr().err
    manifest.unlink()
    assert main(args) == 2
    assert "backend install typescript" in capsys.readouterr().err
    (root / "tsconfig.json").unlink()
    (root / "App.csproj").touch()
    assert main(args) == 2
    assert "dotnet restore" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("manifest", "runtime", "helper"),
    [
        ("App.csproj", "dotnet", "roslyn/RoslynProject.dll"),
        ("tsconfig.json", "node", "typescript/calls.cjs"),
        ("jsconfig.json", "node", "typescript/calls.cjs"),
    ],
)
def test_backend_start_checks_project_files_before_launch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    manifest: str,
    runtime: str,
    helper: str,
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    (root / manifest).touch()
    tools = data_root()
    path = tools / helper
    path.parent.mkdir(parents=True)
    path.touch()
    args = ["backend", "start", "codex", "--workspace", str(root)]
    if runtime == "dotnet":
        (root / "obj").mkdir()
        (root / "obj/project.assets.json").touch()
    else:
        assert main(args) == 2
        assert "backend install typescript" in capsys.readouterr().err
        compiler = path.parent / "node_modules/typescript/lib/typescript.js"
        compiler.parent.mkdir(parents=True)
        compiler.touch()
    suffix = ".exe" if os.name == "nt" else ""
    for tool in ("codex", runtime):
        (tools / (tool + suffix)).touch(mode=0o755)
    monkeypatch.setenv("PATH", str(tools))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected launch"))
    assert main(args) == 0
    preview = capsys.readouterr().out
    assert manifest in preview and runtime in preview and path.name in preview
    assert "not verified" in preview


@pytest.mark.parametrize("name", ["codex", "go"])
def test_backend_start_rejects_workspace_executables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    (root / "go.mod").touch()
    tools = data_root() / "bin"
    tools.mkdir(parents=True)
    suffix = ".exe" if os.name == "nt" else ""
    for tool in ("synapse-go", "go", "codex"):
        ((root if tool == name else tools) / (tool + suffix)).touch(mode=0o755)
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (root, tools))))
    assert main(["backend", "start", "codex", "--workspace", str(root)]) == 2
    assert f"trusted {name} executable" in capsys.readouterr().err


@pytest.mark.parametrize(
    "names",
    [
        ("go.work",),
        ("go.mod", "go.work"),
        ("Cargo.toml",),
        ("App.csproj", "Library.csproj"),
        ("tsconfig.json", "jsconfig.json"),
    ],
)
def test_backend_start_requires_one_supported_root(
    tmp_path: Path, names: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    for name in names:
        (tmp_path / name).touch()
    assert main(["backend", "start", "codex", "--workspace", str(tmp_path)]) == 2
    assert "--mcp-config" in capsys.readouterr().err


@pytest.mark.parametrize("agent", ["claude-code", "opencode", "codex"])
def test_csharp_project_preview(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], agent: str
) -> None:
    from unittest.mock import patch

    root = tmp_path.resolve()
    for name in (
        "Api layer/Api.csproj",
        "Library/Library.csproj",
        "obj/Generated.csproj",
        "Root.csproj",
    ):
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.touch()
    args = ["backend", "list", "csharp", "--workspace", str(root)]
    with patch("subprocess.Popen", side_effect=AssertionError):
        assert main(args) == 0
        listing = capsys.readouterr().out
        assert "Api layer/Api.csproj" in listing and "Library/Library.csproj" in listing
        assert "--project" in listing and "Generated.csproj" not in listing
        assert "Check the workspace directory" not in listing
        assert "one trusted root manifest" not in listing
        args.extend(["--mcp-config", agent])
        assert main(args) == 2
        assert not capsys.readouterr().out
        assert main([*args, "--project", "Api layer/Api.csproj"]) == 0
    config = capsys.readouterr().out
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in config
    assert _preview_args(agent, config) == [
        "-m",
        "synapse",
        "serve",
        "--workspace",
        str(root),
        "--approve-manifest",
        "Api layer/Api.csproj",
    ]


def test_csharp_project_limits(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for i in range(21):
        (tmp_path / f"Project{i:02}.csproj").touch()
    args = ["backend", "list", "csharp", "--workspace", str(tmp_path)]
    assert main(args) == 0
    output = capsys.readouterr().out
    assert "Partial list" in output and "  Project20.csproj" not in output
    preview = [*args, "--mcp-config", "codex", "--project"]
    assert main([*preview, "Project20.csproj"]) == 0
    capsys.readouterr()
    for bad in (
        "./Project00.csproj",
        "../x.csproj",
        str(tmp_path / "Project00.csproj"),
        "missing.csproj",
        "go.mod",
    ):
        assert main([*preview, bad]) == 2
    assert main([*args, "--project", "Project00.csproj"]) == 2
    assert not capsys.readouterr().out


def test_csharp_project_links(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "root"
    root.mkdir()
    target = tmp_path / "outside.csproj"
    target.touch()
    try:
        (root / "alias").symlink_to(tmp_path, target_is_directory=True)
        (root / "linked.csproj").symlink_to(target)
    except OSError:
        pytest.skip("Symlinks unavailable")
    args = ["backend", "list", "csharp", "--workspace", str(root)]
    assert main(args) == 0
    assert "outside.csproj" not in capsys.readouterr().out
    for name in ("alias/outside.csproj", "linked.csproj"):
        assert main([*args, "--mcp-config", "codex", "--project", name]) == 2
    assert not capsys.readouterr().out


def test_start_nested_csharp_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from unittest.mock import patch

    root = tmp_path.resolve() / "repo"
    project = "Api layer/Api.csproj"
    (root / "Api layer/obj").mkdir(parents=True)
    (root / project).touch()
    (root / "Root.csproj").touch()
    (root / "obj").mkdir()
    (root / "obj/project.assets.json").touch()
    tools = data_root()
    (tools / "roslyn").mkdir(parents=True)
    (tools / "roslyn/RoslynProject.dll").touch()
    for name in ("codex", "dotnet"):
        (tools / (name + (".exe" if os.name == "nt" else ""))).touch(mode=0o755)
    monkeypatch.setenv("PATH", str(tools))
    monkeypatch.delenv("SYNAPSE_CSHARP_PROJECT", raising=False)
    args = ["backend", "start", "codex", "--workspace", str(root)]
    with patch("subprocess.run") as launch:
        assert main([*args, "--trust"]) == 2
        assert main([*args, "--project", "../Other.csproj", "--trust"]) == 2
        args.extend(["--project", project])
        assert main([*args, "--trust"]) == 2
        assert "project.assets.json" in capsys.readouterr().err
        (root / "Api layer/obj/project.assets.json").touch()
        assert main(args) == 0
        assert project in capsys.readouterr().out
        launch.assert_not_called()
        launch.return_value.returncode = 0
        assert main([*args, "--trust"]) == 0
        launch.assert_called_once()
        assert launch.call_args.kwargs["cwd"] == root
        env = launch.call_args.kwargs["env"]
        assert env["SYNAPSE_TRUSTED_WORKSPACE"] == str(root)
        assert env["SYNAPSE_CSHARP_PROJECT"] == project
        assert "SYNAPSE_CSHARP_PROJECT" not in os.environ


def test_go_install_checks_digest_before_execution_and_preserves_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "trusted helper"
    source.write_bytes(b"first")
    args = ["backend", "install", "go", "--helper", str(source), "--sha256"]
    store = data_root() / "managed/go"
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert main([*args, "bad"]) == 2
    assert "Go SDK" in capsys.readouterr().err
    monkeypatch.setattr("shutil.which", lambda name: str(tmp_path / name))
    probes = []

    def check(helper: Path) -> None:
        probes.append(helper.read_bytes())
        if probes[-1] == b"incompatible":
            raise ValueError("compiler mismatch")
        (helper.parent / "goroot").write_bytes(b"SDK")

    monkeypatch.setattr("synapse.cli.backend.stage_go_sdk", check)
    assert main([*args, "0" * 64]) == 2
    assert not probes and not (store / "active").exists()
    for data, expected, slot in [
        (b"first", 0, "v1"),
        (b"first", 0, "v1"),
        (b"incompatible", 2, "v1"),
        (b"second", 0, "v2"),
        (b"third", 2, "v2"),
    ]:
        source.write_bytes(data)
        assert main([*args, sha256(data).hexdigest()]) == expected
        assert (store / "active").read_text() == slot
        installed = store / slot / ("synapse-go.exe" if os.name == "nt" else "synapse-go")
        assert installed.read_bytes() == (b"first" if slot == "v1" else b"second")


def test_roslyn_install_checks_build_host_before_activation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from unittest.mock import patch

    package = tmp_path / "Release output"
    package.mkdir()
    args = ["backend", "install", "csharp", "--package", str(package)]
    store = data_root() / "managed/csharp"
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert main(args) == 2
    assert ".NET SDK" in capsys.readouterr().err
    dotnet = tmp_path / "dotnet"
    monkeypatch.setattr("shutil.which", lambda name: str(dotnet))
    host = package / "BuildHost-netcore"
    host.mkdir()
    for folder, name in (
        (package, "RoslynProject"),
        (host, "Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost"),
    ):
        (folder / f"{name}.dll").write_bytes(b"assembly")
        config = folder / f"{name}.runtimeconfig.json"
        config.write_text('{"runtimeOptions":{"tfm":"net11.0"}}')
        runtime: dict[str, dict[str, str]] = {f"{name}.dll": {}, "lib/Dependency.dll": {}}
        manifest = {
            "runtimeTarget": {"name": "net11.0"},
            "targets": {"net11.0": {"lib": {"runtime": runtime}}},
        }
        (folder / f"{name}.deps.json").write_text(json.dumps(manifest))
    (package / "Dependency.dll").write_bytes(b"original")
    with patch("synapse.cli.backend.roslyn_provider", return_value="Roslyn") as probe:
        assert main(args) == 2
        assert "Dependency.dll" in capsys.readouterr().err
        probe.assert_not_called()
        (host / "Dependency.dll").write_bytes(b"dependency")
        assert main(args) == 0
        assert main(args) == 0
        assert probe.call_args.args[0] == dotnet
        assert probe.call_args.args[1].is_relative_to(store)
        assert not (store / "v2").exists()
        host_config = next(host.glob("*.runtimeconfig.json"))
        valid = host_config.read_bytes()
        host_config.write_text("{}")
        assert main(args) == 2
        assert probe.call_count == 2
        assert not (store / "v2").exists()
        host_config.write_bytes(valid)
        (package / "Dependency.dll").write_bytes(b"new")
        probe.return_value = None
        assert main(args) == 2
        assert (store / "active").read_bytes() == b"v1"
        assert (store / "v1/Dependency.dll").read_bytes() == b"original"
        probe.return_value = "Roslyn"
        with patch.object(Path, "replace", side_effect=PermissionError("busy selection")):
            assert main(args) == 2
        assert "busy selection" in capsys.readouterr().err
        assert (store / "active").read_bytes() == b"v1"
        assert (store / "v1/Dependency.dll").read_bytes() == b"original"
        assert not (store / "v2").exists()
        assert main(args) == 0
        assert (store / "active").read_bytes() == b"v2"
        assert (store / "v2/Dependency.dll").read_bytes() == b"new"


def test_java_install_rejects_wrong_protocol(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from unittest.mock import Mock

    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("java", "javac"):
        (tools / (name + (".exe" if os.name == "nt" else ""))).touch(mode=0o700)
    monkeypatch.setenv("JAVA_HOME", str(tmp_path))
    helper = data_root() / "backends/java/SynapseJavac.class"
    helper.parent.mkdir(parents=True)
    helper.write_bytes(b"old")
    dist = Mock()
    dist.locate_file.return_value = tmp_path / "SynapseJavac.java"
    dist.locate_file.return_value.touch()
    monkeypatch.setattr("synapse.cli.backend.distribution", Mock(return_value=dist))
    monkeypatch.setattr(subprocess, "run", Mock(return_value=Mock(stdout=b"old/1\t25")))
    assert main(["backend", "install", "java"]) == 2
    assert "Unsupported javac helper" in capsys.readouterr().err
    assert helper.read_bytes() == b"old"


@pytest.mark.skipif(os.name != "posix", reason="Kotlin installation requires POSIX")
def test_kotlin_prerequisites_and_invalid_plugin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from unittest.mock import Mock

    tools = tmp_path / "bin"
    tools.mkdir()
    monkeypatch.setenv("JAVA_HOME", str(tmp_path))
    monkeypatch.setenv("KOTLIN_HOME", str(tmp_path))
    for name in ("java", "javac"):
        (tools / name).touch(mode=0o700)
    args = ["backend", "install", "kotlin"]
    for missing in ("JAVA_HOME", "KOTLIN_HOME"):
        assert main(["backend", "list", "kotlin"]) == 0
        assert f"Set {missing}" in capsys.readouterr().out
        assert main(args) == 2
        assert f"Set {missing}" in capsys.readouterr().err
        (tools / "jar").touch(mode=0o700)
    (tmp_path / "lib").mkdir()
    for name in ("build.txt", "lib/kotlin-compiler.jar", "lib/kotlin-stdlib.jar"):
        (tmp_path / name).touch()
    plugin = data_root() / "backends/kotlin/synapse-kotlin.jar"
    plugin.parent.mkdir(parents=True)
    plugin.write_bytes(b"old")

    def build(command: list[str], **kwargs: object) -> None:
        stage = Path(command[-1])
        stage.mkdir()
        (stage / plugin.name).write_bytes(b"broken")

    monkeypatch.setattr("synapse.cli.backend.distribution", Mock())
    monkeypatch.setattr(subprocess, "run", build)
    assert main(args) == 2
    assert "Invalid Kotlin helper JAR" in capsys.readouterr().err
    assert plugin.read_bytes() == b"old"


def test_pyright_install_checks_bundle_before_activation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from unittest.mock import patch

    package = tmp_path / "trusted pyright"
    package.mkdir()
    args = ["backend", "install", "python", "--package", str(package)]
    store = data_root() / "managed/python"
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert main(args) == 2
    assert "Node.js" in capsys.readouterr().err
    monkeypatch.setattr("shutil.which", lambda name: str(tmp_path / "node"))
    metadata = package / "package.json"
    metadata.write_text('{"name":"pyright","version":"1.1.414"}')
    with patch("subprocess.run") as probe:
        assert main(args) == 2
        for name in (
            "index.js",
            "langserver.index.js",
            "dist/pyright.js",
            "dist/pyright-langserver.js",
            "dist/vendor.js",
            "dist/pyright-internal.js",
            "dist/typeshed-fallback/stdlib/builtins.pyi",
        ):
            path = package / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        valid = metadata.read_bytes()
        metadata.write_text('{"name":"pyright","version":"0"}')
        assert main(args) == 2
        probe.assert_not_called()
        metadata.write_bytes(valid)
        probe.return_value.stdout = b"pyright 1.1.414"
        assert main(args) == 0
        assert main(args) == 0
        assert probe.call_args.kwargs["cwd"].is_relative_to(store)
        (package / "index.js").write_bytes(b"new")
        probe.return_value.stdout = b"pyright 0"
        assert main(args) == 2
        assert (store / "active").read_bytes() == b"v1"
        assert (store / "v1/index.js").read_bytes() == b"fixture"
        assert not (store / "v2").exists()


def test_rust_install_preserves_layout_and_previous_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from unittest.mock import patch

    package = tmp_path / "rust"
    name = "rust-analyzer.exe" if os.name == "nt" else "rust-analyzer"
    binary = package / "bin" / name
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"fixture")
    binary.chmod(0o700)
    (package / "lib").mkdir()
    (package / "lib/driver").write_bytes(b"driver")
    args = ["backend", "install", "rust", "--package", str(package)]
    store = data_root() / "managed/rust"
    monkeypatch.setattr("shutil.which", lambda name: str(tmp_path / name))
    with patch("synapse.cli.backend.rust_tools") as probe:
        assert main(args) == 2
        for dep, version in (("@bufbuild/protobuf", "2.17.0"), ("@scip-code/scip", "0.10.0")):
            manifest = package / "scip/node_modules" / dep / "package.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"name": dep, "version": version}))
        valid = manifest.read_bytes()
        manifest.write_text("{}")
        assert main(args) == 2
        probe.assert_not_called()
        manifest.write_bytes(valid)
        assert main(args) == main(args) == 0
        installed = store / "v1/bin" / name
        assert str(installed) in capsys.readouterr().out
        assert installed.read_bytes() == b"fixture"
        assert (store / "v1/lib/driver").read_bytes() == b"driver"
        binary.write_bytes(b"updated")
        probe.side_effect = subprocess.TimeoutExpired(name, 5)
        assert main(args) == 2
        assert "timed out" in capsys.readouterr().err
        assert (store / "active").read_bytes() == b"v1"
        assert installed.read_bytes() == b"fixture"
        assert not (store / "v2").exists()
        probe.side_effect = None
        assert main(args) == 0
        assert (store / "active").read_bytes() == b"v2"
