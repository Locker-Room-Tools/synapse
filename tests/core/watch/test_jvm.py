import os
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.core.watch import jvm_sources, project_workspace
from synapse.core.workspace import data_root

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX JVM discovery")


def _java_helper(base: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    java = base / "jdk/bin/java"
    java.parent.mkdir(parents=True)
    java.touch(mode=0o700)
    monkeypatch.setenv("JAVA_HOME", str(java.parent.parent))
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(base / "profile"))
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    helper = data_root() / "backends/java/SynapseJavac.class"
    helper.parent.mkdir(parents=True)
    helper.write_bytes(b"first")
    return helper


def test_automatic_java_rechecks_source_set_and_helper(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = tmp_path.resolve()
    root = base / "project"
    src = root / "src"
    src.mkdir(parents=True)
    (src / "A.java").write_text("class A {}")
    helper = _java_helper(base, monkeypatch)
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


_POM = """<project xmlns="http://maven.apache.org/POM/4.0.0">
<modelVersion>4.0.0</modelVersion><groupId>demo</groupId><artifactId>app</artifactId>
<version>1</version><properties><maven.compiler.release>25</maven.compiler.release></properties>
</project>"""


@pytest.mark.parametrize(
    ("name", "script", "changed"),
    [
        (
            "build.gradle",
            "plugins { id 'java' }",
            "dependencies { implementation project(':lib') }",
        ),
        ("build.gradle.kts", "plugins { java }", 'apply(from = "other.gradle.kts")'),
        ("pom.xml", _POM, _POM.replace("25", "21")),
    ],
)
def test_java_build_rechecks_main_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, script: str, changed: str
) -> None:
    base = tmp_path.resolve()
    root = base / "project"
    for folder in ("src/main/java", "src/test/java", "build/generated"):
        path = root / folder / "A.java"
        path.parent.mkdir(parents=True)
        path.write_text("class A {}")
    build = root / name
    build.write_text(script)
    helper = _java_helper(base, monkeypatch)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    helper.with_suffix(".sha256").write_text(sha256(helper.read_bytes()).hexdigest())
    with patch("synapse.core.semantics.java.JavacCalls.version", return_value="25"):
        host = project_workspace(root)
        assert host and host.provider == "javac"
        assert set(host._inputs()[1]) == {"src/main/java/A.java"}
        build.write_text(changed if name == "pom.xml" else script + "\n" + changed)
        with pytest.raises(ValueError):
            host._inputs()
        build.write_text(script)
        assert set(host._inputs()[1]) == {"src/main/java/A.java"}
        build.unlink()
        with pytest.raises(ValueError):
            host._inputs()


@pytest.mark.parametrize(
    "extra", ["<dependencies/>", "<modules/>", "<build/>", "<parent/>", "<profiles/>"]
)
def test_maven_rejects_unmodeled_inputs(tmp_path: Path, extra: str) -> None:
    source = tmp_path / "src/main/java"
    source.mkdir(parents=True)
    (source / "A.java").touch()
    (tmp_path / "pom.xml").write_text(_POM.replace("</project>", extra + "</project>"))
    with pytest.raises(ValueError):
        jvm_sources(tmp_path.resolve())
