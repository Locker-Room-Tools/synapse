"""Automatic local compilation for a single source-only JVM workspace."""

import os
from collections.abc import Callable, Mapping
from hashlib import sha256
from pathlib import Path
from threading import Event

from synapse.core.backend_paths import find_java_executable, find_java_helper
from synapse.core.semantics import JavacCalls, KotlinCalls, Snapshot
from synapse.core.trust import is_trusted
from synapse.core.watch.semantic import Batch, SemanticWorkspace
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


def jvm_sources(root: Path) -> tuple[str, ...]:
    """Never infer a classpath or merge distinct builds into one compilation."""
    names: list[str] = []
    remaining = 8 * 1024 * 1024
    entries = 20_000
    pending = [root]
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
    if not names or len({Path(n).suffix for n in names}) != 1:
        raise ValueError("Expected one JVM language")
    if any(n.startswith("src/") for n in names) and not all(n.startswith("src/") for n in names):
        raise ValueError("Mixed root and src layouts")
    return tuple(sorted(names))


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
    names = jvm_sources(root)
    kotlin = names[0].endswith(".kt")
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
            return KotlinCalls(root, java, home, plugin, digest, files[0], extra_callers=files[1:])
        return JavacCalls(root, java, content, files)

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
        current = query(jvm_sources(root))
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
    return SemanticWorkspace(
        root,
        provider="kotlinc" if kotlin else "javac",
        version=version,
        inputs=inputs,
        produce=produce,
        path_languages=("kotlin" if kotlin else "java",),
    )
