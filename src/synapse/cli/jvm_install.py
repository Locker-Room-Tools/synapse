"""Explicit offline build execution. Discovery and navigation never invoke this module."""

import json
import os
import shutil
import subprocess
from argparse import Namespace
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from synapse.core.backend_paths import find_java_executable
from synapse.core.semantics.jvm_build import inventory, model_path, read_build
from synapse.core.trust import is_trusted
from synapse.core.watch import project_manifests, project_workspace
from synapse.core.workspace import require_workspace_path


def _capture(root: Path, tool: str, java: Path, temp: Path, language: str) -> list[list[str]]:
    binary = shutil.which("gradle" if tool == "Gradle" else "mvn")
    if not binary or not Path(binary).is_absolute() or Path(binary).resolve().is_relative_to(root):
        raise ValueError(f"Install {tool} on PATH outside the project.")
    assets = Path(__file__).parent
    records = temp / "units"
    records.mkdir()
    env = dict(
        os.environ,
        JAVA_HOME=str(java.parent.parent),
        SYNAPSE_IMPORT=str(records),
        SYNAPSE_LANGUAGE=language,
    )
    if tool == "Gradle":
        args = [
            "--offline",
            "--no-daemon",
            "--no-configuration-cache",
            "--rerun-tasks",
            *(["-Pkotlin.compiler.execution.strategy=in-process"] if language == "kotlin" else []),
            "--init-script",
            str(assets / "import.gradle"),
            "compileJava" if language == "java" else "compileKotlin",
        ]
    else:
        lib = Path(binary).resolve().parents[1] / "lib"
        if not lib.is_dir():
            raise ValueError("Put the Maven distribution's bin directory on PATH.")
        subprocess.run(
            [
                java.with_name("javac"),
                "-proc:none",
                "-cp",
                str(lib / "*"),
                "-d",
                temp,
                assets / "MavenImport.java",
            ],
            cwd=temp,
            check=True,
            timeout=30,
        )
        spy = temp / "capture.jar"
        with ZipFile(spy, "w") as archive:
            archive.write(temp / "MavenImport.class", "MavenImport.class")
            archive.writestr(
                "META-INF/plexus/components.xml",
                "<component-set><components><component><role>org.apache.maven.eventspy.EventSpy</role>"
                "<role-hint>synapse</role-hint><implementation>MavenImport</implementation>"
                "</component></components></component-set>",
            )
        args = [
            "-o",
            "-B",
            *(["-Dkotlin.compiler.daemon=false"] if language == "kotlin" else []),
            f"-Dmaven.ext.class.path={spy}",
            "compile",
        ]
    if not is_trusted(root):
        raise ValueError("JVM workspace approval changed")
    print(f"Running {tool} offline in {root}. Project build code will execute.", flush=True)
    subprocess.run([binary, *args], cwd=root, env=env, check=True, timeout=300)
    return [p.read_text("utf-8").splitlines() for p in sorted(records.glob("unit*.txt"))]


def _verify_module_jar(path: Path, classes: Path) -> None:
    """Only substitute a local compilation for an unmodified Gradle class archive."""
    if (
        path.resolve(strict=True) != path
        or not path.is_file()
        or classes.resolve(strict=True) != classes
    ):
        raise ValueError("Invalid Gradle output")
    expected = {p.relative_to(classes).as_posix(): p for p in classes.rglob("*.class")}
    with ZipFile(path) as jar:
        for info in jar.infolist():
            if not info.filename.endswith(".class"):
                continue
            file = expected.pop(info.filename, None)
            if (
                not file
                or file.resolve(strict=True) != file
                or not file.is_file()
                or info.file_size != file.stat().st_size
                or jar.read(info) != file.read_bytes()
            ):
                raise ValueError("Transformed Gradle class archive")
    if expected:
        raise ValueError("Incomplete Gradle class archive")


def _encode(root: Path, tool: str, stamp: str, records: list[list[str]]) -> bytes:
    hashes = {}
    outputs = {name: row[0] for row in records for name in row[:2]}
    for row in records:
        if len(row) < 5 or "" not in row[4:]:
            raise ValueError(f"Unsupported {tool} compiler configuration")
        for entry in row[4 : row.index("", 4)]:
            if entry in outputs and entry != outputs[entry]:
                _verify_module_jar(Path(entry), Path(outputs[entry]))
            if entry in outputs or entry in hashes:
                continue
            path = Path(entry)
            if path.suffix != ".jar" or path.resolve(strict=True) != path or not path.is_file():
                raise ValueError("Unknown JVM classpath entry")
            with path.open("rb") as stream:
                hashes[entry] = file_digest(stream, "sha256").hexdigest()
    if inventory(root) != stamp or not is_trusted(root):
        raise ValueError("Build inputs or workspace approval changed during import")
    return json.dumps([tool, stamp, records, hashes]).encode()


def install_jvm(args: Namespace) -> int:
    if args.project is None:
        if args.forget:
            raise ValueError("Provide --project with --forget")
        return int(args.installer(args))
    language = args.backend_provider
    try:
        project = Path(args.project)
        descriptor = project.name if project.is_file() else None
        root = require_workspace_path(project.parent if descriptor else project)
        path = model_path(root)
        if os.name != "posix" or path.resolve() != path or path.is_relative_to(root):
            raise ValueError("Use a private POSIX profile outside the project")
        if args.forget:
            path.unlink(missing_ok=True)
            print("Removed JVM build import. Restart connected servers.")
            return 0
        if not is_trusted(root):
            raise ValueError("Review the project and run synapse trust . in its root first.")
        gradle_files = (
            "build.gradle",
            "build.gradle.kts",
            "settings.gradle",
            "settings.gradle.kts",
        )
        if descriptor and descriptor not in (*gradle_files, "pom.xml"):
            raise ValueError("Select a root Gradle build file or pom.xml")
        gradle = any((root / name).is_file() for name in gradle_files)
        maven = (root / "pom.xml").is_file()
        if gradle and maven and not descriptor:
            raise ValueError("Both builds found. Use --project pom.xml or the root Gradle file.")
        if not (gradle or maven) or project_manifests(root):
            raise ValueError("Expected a Gradle or Maven build root")
        tool = "Maven" if (descriptor == "pom.xml" or not gradle) else "Gradle"
        java = find_java_executable(root)
        if java is None:
            raise ValueError("Set JAVA_HOME to a trusted JDK outside the workspace.")
        if args.installer(args):
            return 1
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as tmp:
            stage = Path(tmp)
            stamp = inventory(root)
            path.unlink(missing_ok=True)
            records = _capture(root, tool, java, stage, language)
            raw = _encode(root, tool, stamp, records)
            model = read_build(root, raw)
            if model.language != language:
                raise ValueError(f"Expected {language} compilation inputs")
            (stage / "model").write_bytes(raw)
            (stage / "model").replace(path)
            try:
                host = project_workspace(root)
                if host is None or host.provider != ("javac" if language == "java" else "kotlinc"):
                    raise ValueError(
                        "Cannot load JVM build. Check JAVA_HOME and reinstall the helper."
                    )
                host.analyze_once()
                if host.current() is None:
                    raise ValueError(
                        f"JVM model verification failed: {host.error or 'inputs changed'}"
                    )
            except BaseException:
                if path.is_file() and path.read_bytes() == raw:
                    path.unlink()
                raise
        print(
            f"Imported {tool}. Compilations: {len(model.units)}, sources: {len(model.sources)}, "
            f"dependency JARs: {len(model.jars)}. Restart connected servers."
        )
        return 0
    except (OSError, RuntimeError, BadZipFile, subprocess.SubprocessError) as exc:
        raise ValueError(f"JVM setup failed: {exc}") from exc
