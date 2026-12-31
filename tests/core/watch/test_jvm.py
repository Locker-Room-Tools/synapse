import os
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.core.watch import project_workspace
from synapse.core.workspace import data_root

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX JVM discovery")


def test_automatic_java_rechecks_source_set_and_helper(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = tmp_path.resolve()
    root = base / "project"
    src = root / "src"
    src.mkdir(parents=True)
    (src / "A.java").write_text("class A {}")
    java = base / "jdk/bin/java"
    java.parent.mkdir(parents=True)
    java.touch(mode=0o700)
    monkeypatch.setenv("JAVA_HOME", str(java.parent.parent))
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(base / "profile"))
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    helper = data_root() / "backends/java/SynapseJavac.class"
    helper.parent.mkdir(parents=True)
    helper.write_bytes(b"first")
    with patch("synapse.core.semantics.java.JavacCalls.version", return_value="25") as version:
        assert project_workspace(root) is None
        monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
        assert project_workspace(root) is None
        version.assert_not_called()
        helper.with_suffix(".sha256").write_text(sha256(helper.read_bytes()).hexdigest())
        host = project_workspace(root)
        assert host and host.provider == "javac"
        assert set(host._inputs()[1]) == {"src/A.java"}
        (src / "B.java").touch()
        assert set(host._inputs()[1]) == {"src/A.java", "src/B.java"}
        for path in (root / "pom.xml", root / "build.gradle.kts", src / "K.kt", root / "go.mod"):
            path.touch()
            with pytest.raises(ValueError):
                host._inputs()
            path.unlink()
        (src / "Alias.java").symlink_to(src / "A.java")
        assert project_workspace(root) is None
        (src / "Alias.java").unlink()
        helper.write_bytes(b"changed")
        assert project_workspace(root) is None
        version.assert_called_once()
