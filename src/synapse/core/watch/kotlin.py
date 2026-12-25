"""An explicit host owns the Kotlin toolchain and Java build approval."""

from pathlib import Path

from synapse.core.semantics import KotlinCalls
from synapse.core.watch.semantic import SemanticWorkspace


def kotlin_workspace(
    root: Path,
    *,
    java: Path,
    kotlin_home: Path,
    plugin: Path,
    plugin_sha256: str,
    caller: str,
    source: str,
    source_sha256: str,
    classpath: tuple[Path, ...],
    origin: Path,
    archive_sha256: str,
    extra_callers: tuple[str, ...] = (),
    extra_sources: tuple[tuple[str, str], ...] = (),
) -> SemanticWorkspace:
    """Create an unstarted Kotlin-to-Java monitor for an explicitly approved build."""
    query = KotlinCalls(
        root,
        java,
        kotlin_home,
        plugin,
        plugin_sha256,
        caller,
        source,
        source_sha256,
        classpath,
        origin,
        archive_sha256,
        extra_callers,
        extra_sources,
    )
    query.inputs()
    return SemanticWorkspace(
        root,
        provider="kotlinc",
        version=(kotlin_home / "build.txt").read_text().strip(),
        inputs=query.inputs,
        produce=query.export,
        path_languages=("kotlin", "java"),
    )
