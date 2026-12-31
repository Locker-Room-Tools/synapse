import os
import subprocess
from hashlib import sha256
from pathlib import Path
from threading import Event
from unittest.mock import patch
from zipfile import ZipFile

import pytest

from synapse.cli.jvm_install import _encode
from synapse.cli.main import main
from synapse.core.semantics.jvm_build import inventory, model_path, read_build
from synapse.core.watch import project_workspace

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX JVM import")


def _unit(root: Path, module: str, *cp: Path) -> list[str]:
    output = root / module / "target/classes"
    src = root / module / "src/main/java"
    src.mkdir(parents=True)
    file = src / ("App.java" if module == "app" else "Fees.java")
    file.write_text(
        'package client; class App { int quote() { return demo.Fees.pick(Integer.parseInt("1"));}}'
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
        assert main(["backend", "install", "java", "--project", str(project)]) == 2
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
    # Java 8 source mode has no module for the platform method Integer.parseInt.
    app[2:4] = ["1.8", "source"]
    args = ["backend", "install", "java", "--project", str(project)]
    with (
        patch("synapse.cli.main.install_java", return_value=0),
        patch("synapse.cli.jvm_install._capture", return_value=[app, other, lib]),
    ):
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


def test_project_setup_never_guesses_between_builds(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "build.gradle").touch()
    with (
        patch("synapse.cli.main.install_java", side_effect=AssertionError),
        patch("synapse.cli.jvm_install._capture", side_effect=AssertionError),
    ):
        assert main(["backend", "install", "java", "--project", str(project)]) == 2
        assert "--project pom.xml" in capsys.readouterr().err


def _kotlin_tools(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = project.parent
    java = base / "jdk/bin/java"
    java.parent.mkdir(parents=True)
    java.touch(mode=0o700)
    home = base / "kotlin"
    (home / "lib").mkdir(parents=True)
    (home / "build.txt").write_text("2.3.20")
    monkeypatch.setenv("JAVA_HOME", str(java.parent.parent))
    monkeypatch.setenv("KOTLIN_HOME", str(home))
    plugin = base / "profile/backends/kotlin/synapse-kotlin.jar"
    plugin.parent.mkdir(parents=True)
    plugin.write_bytes(b"helper")
    plugin.with_suffix(".sha256").write_text(sha256(plugin.read_bytes()).hexdigest())


def test_kotlin_setup_checks_model_and_dependencies(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _kotlin_tools(project, monkeypatch)
    base = project.parent
    source = project / "App.kt"
    source.write_text("fun quote() = 42")
    jar = base / "external.jar"
    jar.write_bytes(b"jar")
    output = str(project / "target/classes")
    row = [output, output, "17", "kotlin", str(jar), "", str(source)]
    (project / "build.gradle").touch()
    args = ["backend", "install", "kotlin"]
    with (
        patch("synapse.cli.main.install_kotlin", return_value=0) as install,
        patch("synapse.cli.jvm_install._capture", return_value=[row]) as capture,
        patch("synapse.core.semantics.kotlin.KotlinCalls.export", return_value={}),
    ):
        assert main(args) == 0
        capture.assert_not_called()
        assert main([*args, "--project", str(project / "pom.xml")]) == 0
        assert install.call_count == 2
        assert capture.call_args.args[1] == "Maven"
        assert capture.call_args.args[-1] == "kotlin"
    host = project_workspace(project)
    assert host and host.provider == "kotlinc"
    assert host._inputs()[1] == {"App.kt": source.read_bytes()}
    jar.write_bytes(b"replacement")
    assert project_workspace(project) is None
    jar.write_bytes(b"jar")
    assert project_workspace(project)
    (project / "pom.xml").write_text("<project><!-- removed dependency --></project>")
    assert project_workspace(project) is None


def test_mixed_module_compiler_inputs(project: Path) -> None:
    java = _unit(project, "lib")
    java[3] = "source"
    kotlin = project / "lib/Fees.kt"
    kotlin.write_text("fun rate() = 1")
    kt = [*java[:3], "kotlin", "", str(kotlin), java[-1]]
    stamp = inventory(project)
    with pytest.raises(ValueError, match="Missing Java"):
        _encode(project, "Maven", stamp, [kt])
    with pytest.raises(ValueError, match="Incompatible"):
        _encode(project, "Maven", stamp, [kt, [*java[:2], "11", *java[3:]]])
    model = read_build(project, _encode(project, "Maven", stamp, [kt, java]))
    assert model.mixed and len(model.units) == 1
    assert model.sources == ("lib/Fees.kt", "lib/src/main/java/Fees.java")


def test_incremental_kotlin_replay(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _kotlin_tools(project, monkeypatch)
    modules = project.parent / "jdk/lib/modules"
    modules.parent.mkdir()
    modules.touch()
    rows = []
    for name, dependency in [("lib", ""), ("other", ""), ("app", "lib"), ("top", "app")]:
        source = project / f"{name}.kt"
        source.write_text(f"fun {name}() = 1")
        output = str(project / "target" / name)
        cp = [str(project / "target" / dependency)] if dependency else []
        rows.append([output, output, "17", "kotlin", *cp, "", str(source)])
    path = model_path(project)
    path.parent.mkdir(parents=True)
    path.write_bytes(_encode(project, "Maven", inventory(project), rows))
    compiled: list[str] = []

    def run(
        name: str,
        command: list[Path],
        request: bytes,
        cancel: Event,
        *args: str,
        env: dict[str, str],
    ) -> bytes:
        if "SynapseBytecode" in args:
            for output_dir in args[-4:]:
                assert (Path(output_dir) / "META-INF/main.kotlin_module").is_file()
            return b"done\n"
        source = Path(args[-1])
        compiled.append(source.stem)
        dest = Path(args[args.index("-d") + 1])
        (dest / "META-INF").mkdir(parents=True)
        (dest / "META-INF/main.kotlin_module").write_bytes(source.read_bytes())
        if b"fail" in source.read_bytes():
            raise RuntimeError("Compile failed")
        if b"cancel" in source.read_bytes():
            cancel.set()
        if b"race" in source.read_bytes():
            (project / "top.kt").write_text("fun top() = 4")
        return b""

    monkeypatch.setattr("synapse.core.semantics.kotlin.run_helper", run)
    host = project_workspace(project)
    assert host
    host.analyze_once()
    assert host.current() and set(compiled) == {"lib", "app", "other", "top"}
    for change, expected in [
        ("", []),
        ("other", ["other"]),
        ("top", ["top"]),
        ("lib", ["lib", "app", "top"]),
        ("app", ["app", "top"]),
    ]:
        if change:
            (project / f"{change}.kt").write_text(f"fun {change}() = 2")
        compiled.clear()
        fresh = project_workspace(project)
        assert fresh
        fresh.analyze_once(host)
        assert fresh.current() and compiled == expected
        host = fresh
    for problem in ("fail", "cancel", "race"):
        (project / "top.kt").write_text(problem)
        broken = project_workspace(project)
        assert broken
        broken.analyze_once(host)
        assert broken.current() is None and broken.calls() is None
        assert broken._artifacts == host._artifacts
    (project / "top.kt").write_text("fun top() = 3")
    modules.write_bytes(b"new JDK")
    compiled.clear()
    fresh = project_workspace(project)
    assert fresh
    fresh.analyze_once(host)
    assert fresh.current() and len(compiled) == 4
    top = project / "top.kt"
    top.unlink()
    assert fresh.current() is None and not fresh._artifacts
    top.write_text("fun top() = 3")
    trusted = project_workspace(project)
    assert trusted
    trusted.analyze_once()
    assert trusted.current() and trusted._artifacts
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
    assert trusted.current() is None and not trusted._artifacts


def test_over_budget_compilation_discards_cache(tmp_path: Path) -> None:
    from synapse.core.semantics.jvm_build import save_outputs

    root = tmp_path / "m1"
    root.mkdir()
    with (root / "Large.class").open("wb") as stream:
        stream.truncate(16 * 1024 * 1024)
    cache: dict[str, tuple[tuple[str, bytes], ...]] = {"existing": (("A.class", b"data"),)}
    save_outputs(tmp_path, ["existing", "new"], cache)
    assert not cache
