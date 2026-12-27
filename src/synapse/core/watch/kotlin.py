"""An explicit host owns the Kotlin toolchain and Java build approval."""

from pathlib import Path

from synapse.core.semantics import KotlinCalls, KotlinJavaBuild
from synapse.core.watch.semantic import SemanticWorkspace


def kotlin_workspace(
    root: Path,
    *,
    java: Path,
    kotlin_home: Path,
    plugin: Path,
    plugin_sha256: str,
    caller: str,
    source: str = "",
    source_sha256: str = "",
    classpath: tuple[Path, ...] = (),
    origin: Path | None = None,
    archive_sha256: str = "",
    extra_callers: tuple[str, ...] = (),
    extra_sources: tuple[tuple[str, str], ...] = (),
    java_dependencies: tuple[tuple[Path, str], ...] = (),
    secondary_origin: tuple[Path, str, tuple[str, ...]] | None = None,
    secondary_depends_on_primary: bool = False,
    java_builds: tuple[KotlinJavaBuild, KotlinJavaBuild] | None = None,
) -> SemanticWorkspace:
    """Create an unstarted Kotlin monitor for an explicitly approved build."""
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
        java_dependencies,
        secondary_origin,
        secondary_depends_on_primary,
        java_builds,
    )
    query.inputs(verify=True)
    return SemanticWorkspace(
        root,
        provider="kotlinc",
        version=(kotlin_home / "build.txt").read_text().strip(),
        inputs=query.inputs,
        produce=query.export,
        path_languages=("kotlin", "java") if origin else ("kotlin",),
    )
