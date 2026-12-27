import os
import subprocess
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
    assert "saved definitions only" in text and "embedding host only" in text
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
