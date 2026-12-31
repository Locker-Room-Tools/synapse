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

from synapse.core.backend_paths import find_java_executable, find_java_helper
from synapse.core.semantics.java_build import inventory, model_path, read_build
from synapse.core.trust import is_trusted
from synapse.core.watch import project_manifests, project_workspace
from synapse.core.workspace import require_workspace_path


def _capture(root: Path, tool: str, java: Path, temp: Path) -> list[list[str]]:
    binary = shutil.which("gradle" if tool == "Gradle" else "mvn")
    if not binary or not Path(binary).is_absolute() or Path(binary).resolve().is_relative_to(root):
        raise ValueError(f"Install {tool} on PATH outside the project.")
    assets = Path(__file__).parent
    records = temp / "units"
    records.mkdir()
    env = dict(os.environ, JAVA_HOME=str(java.parent.parent), SYNAPSE_IMPORT=str(records))
    if tool == "Gradle":
        args = [
            "--offline",
            "--no-daemon",
            "--no-configuration-cache",
            "--rerun-tasks",
            "--init-script",
            str(assets / "import.gradle"),
            "compileJava",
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
        args = ["-o", "-B", f"-Dmaven.ext.class.path={spy}", "compile"]
    if not is_trusted(root):
        raise ValueError("Java workspace approval changed")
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
                raise ValueError("Unknown Java classpath entry")
            with path.open("rb") as stream:
                hashes[entry] = file_digest(stream, "sha256").hexdigest()
    if inventory(root) != stamp or not is_trusted(root):
        raise ValueError("Build inputs or workspace approval changed during import")
    return json.dumps([tool, stamp, records, hashes]).encode()


def import_java(args: Namespace) -> int:
    try:
        root = require_workspace_path(args.workspace)
        path = model_path(root)
        if os.name != "posix" or path.resolve() != path or path.is_relative_to(root):
            raise ValueError("Use a private POSIX profile outside the project")
        if args.forget:
            path.unlink(missing_ok=True)
            print("Removed Java build import. Restart connected servers.")
            return 0
        if not is_trusted(root):
            raise ValueError("Review the project and run synapse trust . before importing.")
        java = find_java_executable(root)
        if java is None or find_java_helper(root) is None:
            raise ValueError("Set JAVA_HOME and run synapse backend install java first.")
        gradle = any(
            (root / name).is_file()
            for name in (
                "build.gradle",
                "build.gradle.kts",
                "settings.gradle",
                "settings.gradle.kts",
            )
        )
        if gradle == (root / "pom.xml").is_file() or project_manifests(root):
            raise ValueError("Expected one Gradle or Maven build root")
        tool = "Gradle" if gradle else "Maven"
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as tmp:
            stage = Path(tmp)
            stamp = inventory(root)
            path.unlink(missing_ok=True)
            records = _capture(root, tool, java, stage)
            raw = _encode(root, tool, stamp, records)
            model = read_build(root, raw)
            (stage / "model").write_bytes(raw)
            (stage / "model").replace(path)
            try:
                host = project_workspace(root)
                if host is None or host.provider != "javac":
                    raise ValueError(
                        "Cannot load Java build. Check JAVA_HOME and reinstall the helper."
                    )
                host.analyze_once()
                if host.current() is None:
                    raise ValueError(
                        f"Java model verification failed: {host.error or 'inputs changed'}"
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
        raise ValueError(f"Java import failed: {exc}") from exc
