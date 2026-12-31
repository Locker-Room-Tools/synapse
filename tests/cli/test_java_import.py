import os
import subprocess
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pytest

from synapse.cli.java_import import _encode
from synapse.cli.main import main
from synapse.core.semantics.java_build import inventory, model_path, read_build
from synapse.core.watch import project_workspace

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX JVM import")


def _unit(root: Path, module: str, *cp: Path) -> list[str]:
    output = root / module / "target/classes"
    src = root / module / "src/main/java"
    src.mkdir(parents=True)
    file = src / ("App.java" if module == "app" else "Fees.java")
    file.write_text(
        "package client; class App { int quote() { return demo.Fees.pick(1); } }"
        if module == "app"
        else "package demo; public class Fees { public static int pick(int n) { return n; } }"
    )
    return [str(output), str(output), "17", "release", *map(str, cp), "", str(file)]


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    base = tmp_path.resolve()
    root = base / "repo"
    root.mkdir()
    (root / "pom.xml").write_text("<project/>")
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(base / "profile"))
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    return root


def test_import_requires_trust_and_explicit_command(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
    args = ["--workspace", str(project)]
    with patch("subprocess.Popen", side_effect=AssertionError):
        assert main(["backend", "install", "--detect", *args]) == 0
        assert main(["backend", "import", "java", *args]) == 2
        assert not model_path(project).exists()


def test_import_checks_classpath_and_membership(project: Path) -> None:
    jar = project / "external.jar"
    jar.write_bytes(b"dependency")
    lib = _unit(project, "lib")
    lib[1] = str(project / "lib/build/libs/lib.jar")
    classes = Path(lib[0])
    classes.mkdir(parents=True)
    (classes / "Fees.class").write_bytes(b"original")
    archive = Path(lib[1])
    archive.parent.mkdir(parents=True)
    with ZipFile(archive, "w") as stream:
        stream.write(classes / "Fees.class", "Fees.class")
    app = _unit(project, "app", jar, archive)
    raw = _encode(project, "Gradle", inventory(project), [app, lib])
    model = read_build(project, raw)
    assert model.jars == (jar,)
    assert model.units[1].classpath == ("j0", "m0")
    assert model.hashes == (sha256(jar.read_bytes()).hexdigest(),)
    path = model_path(project)
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    model.check(project)
    Path(lib[-1]).write_text("class Changed {}")
    model.check(project)
    (project / "New.java").touch()
    with pytest.raises(ValueError, match="build changed"):
        model.check(project)
    with pytest.raises(ValueError, match="Ambiguous"):
        read_build(project, _encode(project, "Gradle", inventory(project), [app, lib, lib]))
    with pytest.raises(ValueError):
        read_build(
            project,
            _encode(project, "Gradle", inventory(project), [app, lib[:4] + [app[0]] + lib[4:]]),
        )

    (classes / "Fees.class").write_bytes(b"different")
    with pytest.raises(ValueError, match="Transformed"):
        _encode(project, "Gradle", inventory(project), [app, lib])


@pytest.mark.skipif(not os.getenv("SYNAPSE_TEST_JDK_BIN"), reason="requires an explicit JDK")
def test_import_isolates_duplicate_classes_and_withdraws(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jdk = Path(os.environ["SYNAPSE_TEST_JDK_BIN"]).resolve()
    monkeypatch.setenv("JAVA_HOME", str(jdk.parent))
    helper = model_path(project).parent.parent / "SynapseJavac.class"
    helper.parent.mkdir(parents=True)
    source = Path(__file__).resolve().parents[2] / "backends/java/SynapseJavac.java"
    subprocess.run([jdk / "javac", "-proc:none", "-d", helper.parent, source], check=True)
    helper.with_suffix(".sha256").write_text(sha256(helper.read_bytes()).hexdigest())
    lib = _unit(project, "lib")
    other = _unit(project, "other")
    app = _unit(project, "app", Path(lib[0]))
    args = ["backend", "import", "java", "--workspace", str(project)]
    with patch("synapse.cli.java_import._capture", return_value=[app, other, lib]):
        assert main(args) == 0
    host = project_workspace(project)
    assert host
    host.analyze_once()
    batch = host.calls()
    assert batch
    caller = "app/src/main/java/App.java"
    offset = Path(app[-1]).read_bytes().index(b"pick")
    assert host.at(caller, offset)[0].targets[0].file == "lib/src/main/java/Fees.java"
    (project / "pom.xml").write_text("<project><!-- changed --></project>")
    assert host.current() is None
    assert project_workspace(project) is None
    assert main([*args, "--forget"]) == 0
    assert not model_path(project).exists()
