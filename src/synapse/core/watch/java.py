"""Explicit Java monitor for embedding hosts. No project discovery."""

from hashlib import sha256
from pathlib import Path

from synapse.core.semantics import JavacCalls
from synapse.core.trust import is_trusted
from synapse.core.watch.semantic import SemanticWorkspace


def javac_workspace(
    root: Path,
    *,
    java: Path,
    helper: Path,
    sources: tuple[str, ...],
    helper_digest: str | None = None,
    dependency: Path | None = None,
    classpath: tuple[Path, ...] = (),
) -> SemanticWorkspace:
    """Bind the host's canonical JDK, compiled helper, relative sources and ordered JARs."""
    content = _helper(root, helper)
    if helper_digest is not None and sha256(content).hexdigest() != helper_digest:
        raise ValueError("Java helper changed. Select the sources again.")
    query = JavacCalls(root, java, content, sources, dependency, classpath)
    return _monitor(query)


def gradle_workspace(
    root: Path, *, java: Path, helper: Path, task: str, export: Path, digest: str
) -> SemanticWorkspace:
    """Bind one host-approved JavaCompile export. Never invoke Gradle or discover projects."""
    return _monitor(JavacCalls.from_gradle(root, java, _helper(root, helper), task, export, digest))


def _helper(root: Path, helper: Path) -> bytes:
    if (
        not is_trusted(root)
        or root.resolve(strict=True) != root
        or helper.is_relative_to(root)
        or helper.resolve(strict=True) != helper
        or not helper.is_file()
    ):
        raise ValueError("Expected a trusted root and external javac helper")
    return helper.read_bytes()


def _monitor(query: JavacCalls) -> SemanticWorkspace:
    query.inputs()
    version = query.version()
    if query.gradle and query.gradle.runtime != version:
        raise ValueError("JavaCompile runtime differs from helper JDK")
    return SemanticWorkspace(
        query.root,
        provider="javac",
        version=version,
        inputs=query.inputs,
        produce=query.export,
        path_languages=("java",),
    )
