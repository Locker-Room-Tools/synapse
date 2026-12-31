"""Automatic local compilation for one self-contained JVM source set."""

import os
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping
from hashlib import sha256
from pathlib import Path
from threading import Event
from typing import NamedTuple

from synapse.core.backend_paths import find_java_executable, find_java_helper
from synapse.core.semantics import JavacCalls, KotlinCalls, Snapshot
from synapse.core.semantics.jvm_build import model_path, read_build
from synapse.core.trust import is_trusted
from synapse.core.watch.semantic import Batch, IncrementalCompiler, SemanticWorkspace
from synapse.core.workspace import data_root

_BUILD_FILES = {
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
    "gradlew",
    "mvnw",
    "build.xml",
    "module-info.java",
}


class JvmSources(NamedTuple):
    layout: str
    release: int | None
    files: tuple[str, ...]


def _descriptor(path: Path) -> str:
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Expected a small regular JVM descriptor")
    return path.read_text("utf-8").strip()


def _maven_release(path: Path) -> int:
    text = _descriptor(path)
    error = "Expected a standalone Maven JAR with maven.compiler.release and no dependencies"
    if "<!" in text or "\x00" in text:
        raise ValueError(error)
    try:
        project = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(error) from exc
    ns = "{http://maven.apache.org/POM/4.0.0}" if project.tag.startswith("{") else ""
    allowed = {
        "modelVersion",
        "groupId",
        "artifactId",
        "version",
        "name",
        "packaging",
        "properties",
    }
    if project.tag != ns + "project" or len({child.tag for child in project}) != len(project):
        raise ValueError(error)
    for child in project:
        if child.tag not in {ns + name for name in allowed} or (
            len(child) and child.tag != ns + "properties"
        ):
            raise ValueError(error)
    props = project.find(ns + "properties")
    if (
        project.findtext(ns + "modelVersion") != "4.0.0"
        or project.findtext(ns + "packaging", "jar") != "jar"
        or not all(project.findtext(ns + key) for key in ("groupId", "artifactId", "version"))
        or props is None
        or len(props) != 1
        or props[0].tag != ns + "maven.compiler.release"
        or len(props[0])
        or not re.fullmatch(r"[1-9][0-9]?", props[0].text or "")
    ):
        raise ValueError(error)
    return int(props[0].text or "")


def _layout(root: Path) -> tuple[str, int | None]:
    markers = {
        name for name in _BUILD_FILES if (root / name).exists() or (root / name).is_symlink()
    }
    if not markers:
        return "Source-only", None
    if markers - {"mvnw"} == {"pom.xml"} and not (root / ".mvn").exists():
        return "Maven", _maven_release(root / "pom.xml")
    # shortcut: accept only the literal Java plugin, require a compiler export for custom builds.
    for suffix in ("", ".kts"):
        build = "build.gradle" + suffix
        settings = "settings.gradle" + suffix
        if markers - {"gradlew", settings} != {build}:
            continue
        if any(
            (root / name).exists()
            for name in ("buildSrc", "gradle.properties", "gradle/libs.versions.toml")
        ):
            break
        if settings in markers and not re.fullmatch(
            r"""rootProject[.]name\s*=\s*(["'])[a-zA-Z0-9_.-]+\1""", _descriptor(root / settings)
        ):
            break
        plugin = r'java|id\("java"\)' if suffix else r"""id\s+(["'])java\1"""
        if re.fullmatch(r"plugins\s*\{\s*(?:" + plugin + r")\s*\}", _descriptor(root / build)):
            return "Gradle", None
    raise ValueError("Unsupported JVM build configuration")


def jvm_sources(root: Path) -> JvmSources:
    """Never infer a classpath or merge distinct builds into one compilation."""
    layout, release = _layout(root)
    standalone = layout == "Source-only"
    names: list[str] = []
    remaining = 8 * 1024 * 1024
    entries = 20_000
    pending = [root if standalone else root / "src/main/java"]
    while pending:
        directory = pending.pop()
        if directory.resolve(strict=True) != directory:
            raise ValueError("Linked JVM directory")
        for path in directory.iterdir():
            entries -= 1
            if entries < 0 or path.name in _BUILD_FILES or path.suffix in {".jar", ".kts"}:
                raise ValueError("Expected a bounded source-only JVM workspace")
            if directory == root / "src" and path.name in {
                "test",
                "androidTest",
                "integrationTest",
            }:
                raise ValueError("Multiple JVM source sets")
            if path.name == ".git" and directory == root:
                continue
            if path.is_symlink() or path.is_junction():
                raise ValueError("Linked JVM input")
            if path.is_dir():
                if path.name == ".git":
                    raise ValueError("Nested repository")
                if path.name == "src" or directory != root:
                    pending.append(path)
                continue
            if path.suffix not in {".java", ".kt"}:
                continue
            relative = path.relative_to(root)
            if not path.is_file() or not str(relative).isprintable():
                raise ValueError("Expected regular JVM sources")
            remaining -= path.stat().st_size
            if remaining < 0:
                raise ValueError("JVM sources exceed 8 MiB")
            names.append(relative.as_posix())
    if (
        not names
        or (not standalone and any(n.endswith(".kt") for n in names))
        or len({Path(n).suffix for n in names}) != 1
    ):
        raise ValueError("Expected one JVM language")
    if any(n.startswith("src/") for n in names) and not all(n.startswith("src/") for n in names):
        raise ValueError("Mixed root and src layouts")
    return JvmSources(layout, release, tuple(sorted(names)))


def automatic_jvm(root: Path, manifests: Callable[[Path], list[Path]]) -> SemanticWorkspace | None:
    if os.name != "posix" or not is_trusted(root):
        return None
    java = find_java_executable(root)
    if java is None:
        return None
    helper = find_java_helper(root)
    plugin = data_root() / "backends/kotlin/synapse-kotlin.jar"
    if helper is None and not plugin.is_file():
        return None
    path = model_path(root)
    model = None
    if path.exists():
        if path.resolve(strict=True) != path or path.is_relative_to(root) or not path.is_file():
            raise ValueError("Invalid JVM profile")
        model = read_build(root, path.read_bytes())
        layout, release, names = model.tool, None, model.sources
    else:
        layout, release, names = jvm_sources(root)
    kotlin = model.language == "kotlin" if model else names[0].endswith(".kt")
    tool = plugin if kotlin else helper
    if (
        tool is None
        or not tool.is_file()
        or tool.resolve(strict=True) != tool
        or tool.is_relative_to(root)
    ):
        return None
    pin = tool.with_suffix(".sha256")
    if pin.resolve(strict=True) != pin or not pin.is_file() or pin.stat().st_size != 64:
        return None
    digest = pin.read_text("ascii")
    content = tool.read_bytes()
    if sha256(content).hexdigest() != digest:
        return None
    home = Path(os.environ.get("KOTLIN_HOME", ""))
    if kotlin and not home.is_absolute():
        return None

    if kotlin:
        home = home.resolve(strict=True)

    def query(files: tuple[str, ...]) -> JavacCalls | KotlinCalls:
        if kotlin:
            return KotlinCalls(
                root,
                java,
                home,
                plugin,
                digest,
                files[0],
                extra_callers=files[1:],
                model=model,
                classpath=model.jars if model else (),
            )
        return JavacCalls(
            root,
            java,
            content,
            files,
            maven_release=release,
            model=model,
            classpath=model.jars if model else (),
        )

    def inputs() -> tuple[str, dict[str, bytes]]:
        if (
            not is_trusted(root)
            or manifests(root)
            or tool.resolve(strict=True) != tool
            or not tool.is_file()
            or pin.resolve(strict=True) != pin
            or not pin.is_file()
            or pin.read_text("ascii") != digest
            or tool.read_bytes() != content
        ):
            raise ValueError("JVM approval or helper changed")
        if model:
            return (
                initial.inputs(verify=True)
                if isinstance(initial, KotlinCalls)
                else initial.inputs()
            )
        if path.exists():
            raise ValueError("JVM build imported. Restart the server.")
        current_layout, current_release, files = jvm_sources(root)
        if (current_layout, current_release) != (layout, release):
            raise ValueError("JVM build changed")
        current = query(files)
        return current.inputs(verify=True) if isinstance(current, KotlinCalls) else current.inputs()

    def produce(
        snapshot: Snapshot, sources: Mapping[str, bytes], stop: Event
    ) -> Batch | tuple[Batch, frozenset[str]]:
        return query(tuple(sources)).export(snapshot, sources, stop)

    initial = query(names)
    inputs()
    version = (
        initial.version()
        if isinstance(initial, JavacCalls)
        else (initial.home / "build.txt").read_text().strip()
    )
    mixed = model is not None and model.mixed
    return SemanticWorkspace(
        root,
        provider="jvm-bytecode" if mixed else "kotlinc" if kotlin else "javac",
        version=version,
        inputs=inputs,
        produce=IncrementalCompiler(initial.export)
        if isinstance(initial, KotlinCalls) and model and len(model.units) > 1
        else produce,
        path_languages=("kotlin", "java") if mixed else ("kotlin" if kotlin else "java",),
    )
