import os
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.cli.main import main
from synapse.core.workspace import data_root

_DETECT = ["backend", "install", "--detect"]


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))


def _touch(root: Path, *names: str) -> None:
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def test_preview_is_read_only_in_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    _touch(root, "go.mod", "src/My App/My App.csproj", "tsconfig.json", "pyrightconfig.json")
    (root / ".git").mkdir()
    monkeypatch.chdir(root)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    before = set(tmp_path.rglob("*")), dict(os.environ)
    with (
        patch("subprocess.Popen", side_effect=AssertionError),
        patch("socket.socket.connect", side_effect=AssertionError),
        patch("urllib.request.urlopen", side_effect=AssertionError),
        patch("urllib.request.build_opener", side_effect=AssertionError),
        patch("synapse.core.languages.grammar_install.prefetch", side_effect=AssertionError),
        patch("synapse.cli.main.install_go", side_effect=AssertionError),
        patch("synapse.cli.main.install_package", side_effect=AssertionError),
        patch("synapse.cli.main.install_typescript", side_effect=AssertionError),
    ):
        assert main(_DETECT) == 0
    result = capsys.readouterr()
    assert not result.err
    assert "Preview only" in result.out
    assert "--approve-manifest go.mod" in result.out
    assert "--approve-manifest 'src/My App/My App.csproj'" in result.out
    for family in ("go", "csharp"):
        assert (
            f"macOS arm64, Linux x86_64 or Windows x64 release: "
            f"synapse backend install {family}" in result.out
        )
    assert "synapse backend install go --helper FILE --sha256 DIGEST" in result.out
    assert "synapse backend install csharp --package DIR" in result.out
    for family in ("typescript", "python"):
        assert f"Pinned npm archive: synapse backend install {family}\n" in result.out
        assert f"synapse backend install {family} --package DIR" in result.out
    assert "obj/project.assets.json" in result.out
    assert "once per family" in result.out
    assert (set(tmp_path.rglob("*")), dict(os.environ)) == before
    assert not data_root().exists()


def test_go_work_and_independent_modules(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _touch(tmp_path, "go.work", "a/go.mod", "b/go.mod", "nested/deeper/go.mod", "src/App.csproj")
    (tmp_path / "go.work").write_text("go 1.24\nuse ../outside\n", encoding="utf-8")
    assert main([*_DETECT, "--workspace", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Choose a project explicitly" in out
    assert "--approve-manifest go.work" in out
    assert "shared Go build after reviewing its module paths" in out
    assert "--approve-manifest a/go.mod" in out and "--approve-manifest b/go.mod" in out
    assert "one or two sibling modules" in out
    assert "separate session" in out
    assert f"repeat detection with --workspace {str(tmp_path / 'nested/deeper')!r}" in out
    assert "--approve-manifest nested/deeper/go.mod" not in out
    assert "../outside" not in out


def test_independent_go_modules_with_no_go_work(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _touch(tmp_path, "a/go.mod", "b/go.mod", "c/go.mod")
    assert main([*_DETECT, "--workspace", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "one or two sibling modules" in out
    assert all(f"--approve-manifest {module}/go.mod" in out for module in ("a", "b", "c"))
    assert "go.work" not in out


def test_standalone_go_work(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _touch(tmp_path, "go.work")
    assert main([*_DETECT, "--workspace", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "--approve-manifest go.work" in out
    assert "Choose a project explicitly" not in out


def test_ambiguous_csharp_and_root_backend_manifests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _touch(
        tmp_path,
        "src/A.csproj",
        "src/B.csproj",
        "tsconfig.json",
        "jsconfig.json",
        "Cargo.toml",
        "pyrightconfig.json",
        "nested/tsconfig.json",
    )
    assert main([*_DETECT, "--workspace", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.count("Choose a project explicitly") == 2
    for name in (
        "src/A.csproj",
        "src/B.csproj",
        "tsconfig.json",
        "jsconfig.json",
        "Cargo.toml",
        "pyrightconfig.json",
    ):
        assert f"--approve-manifest {name}" in out
    assert "nested/tsconfig.json" not in out


def test_preview_respects_ignore_layers_and_does_not_search_parents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    _touch(tmp_path, "go.mod", "config/synapse/ignore")
    (tmp_path / "config/synapse/ignore").write_text("local/\n", encoding="utf-8")
    _touch(root, "src/App.csproj", "src/Hidden.csproj", "local/go.mod", "obj/gen.csproj")
    (root / ".git").mkdir()
    (root / ".synapseignore").write_text("/src/*.csproj\n!/src/App.csproj\n", encoding="utf-8")
    monkeypatch.chdir(root / "src")
    assert main([*_DETECT, "--workspace", str(root)]) == 0
    out = capsys.readouterr().out
    assert "src/App.csproj" in out
    assert all(name not in out for name in ("Hidden.csproj", "go.mod", "gen.csproj"))
    (root / "src/App.csproj").unlink()
    (root / "src/Hidden.csproj").unlink()
    _touch(root, "go.mod")
    assert main(_DETECT) == 0
    assert "No supported backend manifests found" in capsys.readouterr().out


def test_preview_skips_symlinks_and_nested_checkouts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, outside = tmp_path / "repo", tmp_path / "outside"
    _touch(outside, "Other.csproj", "go.mod")
    _touch(root, "src/App.csproj", "worktree/Extra.csproj")
    _touch(root, "Cargo.toml")
    _touch(outside, "Cargo.lock")
    (root / "worktree/.git").write_text(f"gitdir: {outside}\n", encoding="utf-8")
    try:
        (root / "go.mod").symlink_to(outside / "go.mod")
        (root / "Cargo.lock").symlink_to(outside / "Cargo.lock")
        (root / "alias").symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")
    assert main([*_DETECT, "--workspace", str(root)]) == 0
    out = capsys.readouterr().out
    assert "src/App.csproj" in out
    assert "Cargo.lock missing or linked" in out
    assert all(name not in out for name in ("Other.csproj", "go.mod", "Extra.csproj"))

    (outside / "ignore").write_text("*.csproj\n", encoding="utf-8")
    (root / ".synapseignore").symlink_to(outside / "ignore")
    assert main([*_DETECT, "--workspace", str(root)]) == 2
    assert "Expected an unlinked workspace ignore input" in capsys.readouterr().err


def test_preview_reports_partial_discovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _touch(tmp_path, "A.csproj", "B.csproj")
    monkeypatch.setattr("synapse.cli.backend_detection._MANIFEST_LIMIT", 1)
    assert main([*_DETECT, "--workspace", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Partial discovery" in out
    assert "A.csproj" in out and "B.csproj" not in out


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--workspace", "."],
        ["--workspace", ".", "java"],
        ["--detect", "java"],
        ["java", "--detect"],
        ["--detect", "go", "--helper", "file", "--sha256", "value"],
        ["--detect", "typescript", "--package", "pkg", "--workspace", ".", "--mcp-config", "codex"],
        ["--detect", "--package", "pkg"],
        ["--detect", "--helper", "file", "--sha256", "value"],
        ["--detect", "--mcp-config", "codex"],
        ["--detect", "--trust"],
    ],
)
def test_invalid_install_combinations_do_not_dispatch(args: list[str]) -> None:
    with (
        patch("synapse.cli.main.preview_backend_install", side_effect=AssertionError),
        patch("synapse.cli.main.install_java", side_effect=AssertionError),
        patch("synapse.cli.main.install_go", side_effect=AssertionError),
        patch("synapse.cli.main.install_typescript", side_effect=AssertionError),
        pytest.raises(SystemExit) as exc,
    ):
        main(["backend", "install", *args])
    assert exc.value.code == 2


def test_invalid_workspace(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*_DETECT, "--workspace", str(tmp_path / "missing")]) == 2
    assert "Cannot read workspace directory" in capsys.readouterr().err


def test_preview_rust_lock_and_explicit_sources(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [*_DETECT, "--workspace", str(tmp_path)]
    with patch("subprocess.Popen", side_effect=AssertionError):
        assert main(args) == 0
        out = capsys.readouterr().out
        assert "backend list java" in out and "backend list kotlin" in out
        _touch(tmp_path, "Cargo.toml")
        assert main(args) == 0
        out = capsys.readouterr().out
        assert "Cargo.lock missing or linked" in out and "backend list rust" in out
        _touch(tmp_path, "Cargo.lock")
        assert main(args) == 0
        assert "Cargo.lock found. Freshness untested" in capsys.readouterr().out


@pytest.mark.skipif(os.name != "posix", reason="POSIX JVM discovery")
def test_preview_standalone_kotlin_is_passive(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [*_DETECT, "--workspace", str(tmp_path)]
    _touch(tmp_path, *(f"src/File{i}.kt" for i in range(100)))
    with patch("subprocess.Popen", side_effect=AssertionError):
        assert main(args) == 0
        out = capsys.readouterr().out
        assert "100 files" in out and "backend install kotlin" in out
        _touch(tmp_path, "settings.gradle.kts")
        assert main(args) == 0
        assert "backend install kotlin" not in capsys.readouterr().out


@pytest.mark.skipif(os.name != "posix", reason="POSIX JVM discovery")
def test_gradle_preview_never_runs_build(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [*_DETECT, "--workspace", str(tmp_path)]
    _touch(tmp_path, "src/main/java/App.java", "src/test/java/App.java", "gradlew")
    (tmp_path / "build.gradle.kts").write_text("plugins { java }")
    settings = tmp_path / "settings.gradle.kts"
    settings.write_text('rootProject.name = "demo"')
    with patch("subprocess.Popen", side_effect=AssertionError):
        assert main(args) == 0
        assert "Gradle candidate: java (1 file)" in capsys.readouterr().out
        settings.write_text('include(":lib")')
        assert main(args) == 0
        assert "backend install java" not in capsys.readouterr().out
