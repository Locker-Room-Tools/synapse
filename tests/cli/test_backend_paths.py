import os
from pathlib import Path

import pytest

from synapse.core.backend_paths import find_java_executable, find_java_helper, find_sourcekit_lsp
from synapse.core.workspace import data_root


def test_java_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path.resolve() / "jdk"
    java = home / "bin" / ("java.exe" if os.name == "nt" else "java")
    java.parent.mkdir(parents=True)
    java.touch(mode=0o755)
    monkeypatch.setenv("PATH", str(java.parent))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("JAVA_HOME", "jdk")
    assert find_java_executable() is None
    monkeypatch.setenv("JAVA_HOME", str(home))
    assert find_java_executable() == java
    assert find_java_executable(home) is None
    assert find_java_helper() is None
    assert not data_root().exists()
    helper = data_root() / "backends/java/SynapseJavac.class"
    helper.parent.mkdir(parents=True)
    helper.touch()
    assert find_java_helper() == helper
    assert find_java_helper(tmp_path.resolve()) is None
    monkeypatch.setenv("SYNAPSE_DATA_DIR", data_root().name)
    assert find_java_helper() is None


@pytest.mark.skipif(os.name != "posix", reason="POSIX SourceKit pilot")
def test_sourcekit_skips_unsafe_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve() / "project"
    root.mkdir()
    monkeypatch.chdir(root)
    (root / "sourcekit-lsp").touch(mode=0o755)
    alias = root.parent / "alias"
    alias.symlink_to(root)
    linked = root.parent / "linked"
    linked.mkdir()
    (linked / "sourcekit-lsp").symlink_to(root / "sourcekit-lsp")
    tool = root.parent / "sourcekit-lsp"
    tool.touch(mode=0o644)
    monkeypatch.setenv(
        "PATH", f":.:../project:{root}:{root.parent / 'PROJECT'}:{alias}:{linked}:{root.parent}"
    )
    assert find_sourcekit_lsp(root) is None
    tool.chmod(0o755)
    assert find_sourcekit_lsp(root) == tool
