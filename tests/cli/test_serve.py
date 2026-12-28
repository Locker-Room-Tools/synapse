"""CLI approval is explicit and scoped to the existing host contract."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.cli.main import main
from synapse.mcp.profiles import ToolProfile
from tests.core.navigation.test_swift_definition import package as package

PAIR = ("go.mod", "tsconfig.json")


@pytest.mark.parametrize(
    "names",
    [
        (),
        PAIR,
        PAIR[::-1],
        ("api/go.mod", "rates/go.mod"),
        ("rates/go.mod",),
        ("go.mod",),
        ("Cargo.toml", "go.mod"),
        (*PAIR, "Cargo.toml", "Api/Api.csproj", "pyrightconfig.json"),
        ("tsconfig.json", "Cargo.toml"),
        ("Cargo.toml", "tsconfig.json"),
        ("Api/Api.csproj",),
    ],
)
def test_serve_approval(names: tuple[str, ...]) -> None:
    flags = [arg for name in names for arg in ("--approve-manifest", name)]
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
    ):
        assert main(["serve", "--workspace", ".", "--profile", "full", *flags]) == 0
        run.assert_called_once_with(
            workspace_path=".",
            profile=ToolProfile.FULL,
            available_update=None,
            approved_manifests=tuple(sorted(names)) or None,
            approved_monitors=(),
        )


@pytest.mark.parametrize(
    "names",
    [
        ("go.mod",),
        ("Api/Api.csproj",),
        ("tsconfig.json", "tsconfig.json"),
        (*PAIR, "go.mod"),
        ("Cargo.toml",),
        ("Cargo.toml", "Cargo.toml"),
        (*PAIR, "jsconfig.json"),
        ("../go.mod", "tsconfig.json"),
        ("alpha/go.mod", "beta/go.mod"),
        ("go.mod", "go.work"),
    ],
)
def test_invalid_approval_never_starts_stdio(
    names: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    flags = [arg for name in names for arg in ("--approve-manifest", name)]
    with patch("synapse.cli.main.run") as run:
        assert main(["serve", *flags]) == 2
        run.assert_not_called()
    output = capsys.readouterr()
    assert "--approve-manifest" in output.err and not output.out


@pytest.mark.parametrize(
    "entry", ["../App.csproj", "/App.csproj", "C:/App.csproj", "a//b.csproj", "a/../b.csproj"]
)
def test_invalid_csharp_entry_never_starts_stdio(entry: str) -> None:
    with patch("synapse.cli.main.run") as run:
        assert main(["serve", "--workspace", ".", "--approve-manifest", entry]) == 2
        run.assert_not_called()


JAVA = [
    "--java-executable",
    "/jdk/bin/java",
    "--java-helper",
    "/tools/SynapseJavac.class",
    "--java-source",
    "App.java",
]


@pytest.mark.parametrize(
    "flags",
    [
        JAVA,
        ["--workspace", ".", *JAVA[:-2]],
        [
            "--workspace",
            ".",
            *JAVA,
            "--approve-manifest",
            "go.mod",
            "--approve-manifest",
            "tsconfig.json",
        ],
    ],
)
def test_java_requires_a_complete_standalone_project(flags: list[str]) -> None:
    with patch("synapse.cli.main.run") as run, patch("synapse.cli.main.javac_workspace") as java:
        assert main(["serve", *flags]) == 2
        java.assert_not_called()
        run.assert_not_called()


@pytest.mark.parametrize("grant", ["missing", "parent", "trusted"])
def test_java_failure_never_enables_discovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, grant: str, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path.resolve()
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    if grant != "missing":
        monkeypatch.setenv(
            "SYNAPSE_TRUSTED_WORKSPACE", str(root if grant == "trusted" else root.parent)
        )
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.javac_workspace", side_effect=RuntimeError) as java,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
    ):
        assert main(["serve", "--workspace", str(root), *JAVA]) == 0
        assert java.call_count == int(grant == "trusted")
        assert run.call_args.kwargs["approved_manifests"] == ()
        assert run.call_args.kwargs["approved_monitors"] == ()
    output = capsys.readouterr()
    assert "Structural navigation only" in output.err and not output.out


def test_java_forwards_only_explicit_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.javac_workspace") as java,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
    ):
        assert (
            main(["serve", "--workspace", str(root), *JAVA, "--java-source", "src/Fees.java"]) == 0
        )
        java.assert_called_once_with(
            root, java=Path(JAVA[1]), helper=Path(JAVA[3]), sources=("App.java", "src/Fees.java")
        )
        assert run.call_args.kwargs["approved_monitors"] == (java.return_value,)
        assert run.call_args.kwargs["approved_manifests"] == ()


def test_java_directory_freezes_a_sorted_list_only_after_grant(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path.resolve()
    folder = root / "src/main/java"
    (folder / "pkg").mkdir(parents=True)
    (folder / "pkg/Z.java").touch()
    (folder / "A.java").touch()
    (folder / "B.JAVA").touch()
    (folder / "module.txt").touch()
    (root / "src/Test.java").touch()
    args = ["serve", "--workspace", str(root), *JAVA[:-2], "--java-source-dir", "src/main/java"]
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.javac_workspace") as java,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
    ):
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root.parent))
        with patch("synapse.cli.main._java_directory_sources") as discover:
            assert main(args) == 0
            discover.assert_not_called()
            java.assert_not_called()
            assert run.call_args.kwargs["approved_monitors"] == ()
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        assert main(args) == 0
        (folder / "Late.java").touch()
        assert java.call_args.kwargs["sources"] == (
            "src/main/java/A.java",
            "src/main/java/pkg/Z.java",
        )
        assert main(args) == 0
        assert java.call_args.kwargs["sources"] == (
            "src/main/java/A.java",
            "src/main/java/Late.java",
            "src/main/java/pkg/Z.java",
        )
        assert run.call_args.kwargs["approved_monitors"] == (java.return_value,)


@pytest.mark.parametrize("extra", [["--java-source", "A.java"], ["--java-source-dir", "more"]])
def test_java_rejects_mixed_selections(extra: list[str]) -> None:
    with patch("synapse.cli.main.run") as run:
        assert (
            main(["serve", "--workspace", ".", *JAVA[:-2], "--java-source-dir", "src", *extra]) == 2
        )
        run.assert_not_called()


@pytest.mark.parametrize(
    "name",
    [
        "",
        ".",
        "../other",
        "src/../other",
        "empty",
        "missing",
        "A.java",
        "absolute",
        "file-link",
        "folder-link",
        "ancestor-link",
    ],
)
def test_java_directory_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    root = tmp_path.resolve() / "project"
    (root / "src").mkdir(parents=True)
    (root / "src/Valid.java").touch()
    (root / "A.java").touch()
    (root / "empty").mkdir()
    (root / "other").mkdir()
    (root / "other/Other.java").touch()
    outside = root.parent / "other"
    (outside / "nested").mkdir(parents=True)
    (outside / "nested/Foreign.java").touch()
    if name == "absolute":
        name = str(root / "src")
    if name.endswith("-link"):
        try:
            if name == "file-link":
                (root / "src/Link.java").symlink_to(outside / "nested/Foreign.java")
            else:
                (root / "src/link").symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"Symlinks unavailable: {exc}")
        name = "src/link/nested" if name == "ancestor-link" else "src"
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.javac_workspace") as java,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
    ):
        assert main(["serve", "--workspace", str(root), *JAVA[:-2], "--java-source-dir", name]) == 0
        java.assert_not_called()
        assert run.call_args.kwargs["approved_manifests"] == ()
        assert run.call_args.kwargs["approved_monitors"] == ()


@pytest.mark.parametrize(
    "flags",
    [
        [],
        ["--workspace", ".", *JAVA],
        ["--workspace", ".", "--approve-manifest", "go.mod", "--approve-manifest", "tsconfig.json"],
    ],
)
def test_swift_requires_one_explicit_workspace(flags: list[str]) -> None:
    with patch("synapse.cli.main.run") as run:
        assert main(["serve", "--swift-sourcekit-lsp", "/tools/sourcekit-lsp", *flags]) == 2
        run.assert_not_called()


@pytest.mark.parametrize("failure", ["untrusted", "nonexecutable", "inside"])
def test_swift_failure_never_enables_discovery(
    failure: str, package: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = package
    binary = (root if failure == "inside" else root.parent) / "Tool.swift"
    binary.write_text("func example() {}\n")
    if failure != "nonexecutable":
        binary.chmod(0o755)
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    if failure != "untrusted":
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
    ):
        assert main(["serve", "--workspace", str(root), "--swift-sourcekit-lsp", str(binary)]) == 0
        assert run.call_args.kwargs["approved_manifests"] == ()
        assert run.call_args.kwargs["sourcekit_lsp"] is None
    output = capsys.readouterr()
    assert "Structural navigation only" in output.err and not output.out


def test_serve_discovery_requires_selection_and_trust(
    package: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["serve", "--workspace", str(package)]
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
        patch("synapse.cli.main.find_java_executable", return_value=None) as java,
        patch("synapse.cli.main.find_java_helper", return_value=None) as helper,
        patch("synapse.cli.main.find_sourcekit_lsp", return_value=None) as swift,
        patch("synapse.cli.main.javac_workspace") as monitor,
    ):
        assert main(args) == 0
        monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
        for flags in (["--swift-sourcekit-lsp"], ["--java-source", "App.java"]):
            assert main([*args, *flags]) == 0
        for find in (java, helper, swift):
            find.assert_not_called()
        assert "SYNAPSE_TRUSTED_WORKSPACE" in capsys.readouterr().err
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(package))
        assert main([*args, "--java-source", "App.java"]) == 0
        assert run.call_args.kwargs["approved_monitors"] == ()
        monitor.assert_not_called()
        err = capsys.readouterr().err
        assert "JAVA_HOME" in err and "synapse backend install java" in err
        assert main([*args, "--swift-sourcekit-lsp"]) == 0
        assert run.call_args.kwargs["sourcekit_lsp"] is None
        assert "--swift-sourcekit-lsp PATH" in capsys.readouterr().err


@pytest.mark.skipif(os.name != "posix", reason="POSIX SourceKit pilot")
def test_swift_discovery_preserves_explicit_path(
    package: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = package.parent / "sourcekit-lsp"
    tool.touch(mode=0o755)
    monkeypatch.setenv("PATH", str(tool.parent))
    args = ["serve", "--workspace", str(package), "--swift-sourcekit-lsp"]
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
    ):
        assert main(args) == 0
        assert run.call_args.kwargs["sourcekit_lsp"] == tool
        assert main([*args, str(package.parent / "missing")]) == 0
        assert run.call_args.kwargs["sourcekit_lsp"] is None


def test_kotlin_selection_is_exclusive_and_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path.resolve()
    args = [
        "serve",
        "--workspace",
        str(root),
        "--kotlin-caller",
        "App.kt",
        "--kotlin-target",
        "App.java",
        "0" * 64,
        "--kotlin-jar",
        "/lib.jar",
        "0" * 64,
        "--kotlin-plugin",
        "/plugin.jar",
        "0" * 64,
    ]
    with (
        patch("synapse.cli.main.run") as run,
        patch("synapse.cli.main.updates.startup_notice", return_value=None),
        patch("synapse.cli.main.kotlin_workspace") as monitor,
    ):
        assert main(args[:-3]) == 2
        assert main([*args, "--kotlin-source", "App.kt"]) == 2
        assert main(args[:3] + ["--kotlin-source", "App.kt"]) == 2
        for extra in (
            ["--java-source", "App.java"],
            ["--swift-sourcekit-lsp"],
            ["--approve-manifest", "go.mod", "--approve-manifest", "tsconfig.json"],
        ):
            assert main([*args, *extra]) == 2
        run.assert_not_called()
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        monkeypatch.delenv("KOTLIN_HOME", raising=False)
        assert main(args) == 0
        monitor.assert_not_called()
        assert run.call_args.kwargs["approved_manifests"] == ()
        assert run.call_args.kwargs["approved_monitors"] == ()
        assert "Structural navigation only" in capsys.readouterr().err
