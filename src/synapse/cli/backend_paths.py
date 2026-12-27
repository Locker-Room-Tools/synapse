"""Read-only local tool discovery. A detected file grants no trust or activation."""

import os
from pathlib import Path

from synapse.core.workspace import DATA_ROOT_ENV_VAR, data_root


def _external(path: Path, root: Path | None, *, executable: bool = True) -> Path | None:
    if not path.is_absolute() or ".." in path.parts or (root and path.is_relative_to(root)):
        return None
    try:
        resolved = path.resolve(strict=True)
        # A case-insensitive filesystem can spell the same workspace several ways.
        if root and any(
            root.samefile(parent) for parent in set(resolved.parents) | set(path.parents)
        ):
            return None
        if not resolved.is_file():
            return None
        if executable:
            return resolved if os.access(resolved, os.X_OK) else None
        if resolved == path and os.access(resolved, os.R_OK):
            return resolved
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def find_java_executable(root: Path | None = None) -> Path | None:
    """Use only the host's absolute JAVA_HOME, never java on PATH."""
    home = Path(os.environ.get("JAVA_HOME", ""))
    return _external(home / "bin" / ("java.exe" if os.name == "nt" else "java"), root)


def find_java_helper(root: Path | None = None) -> Path | None:
    """Check the private install location without creating directories."""
    override = os.getenv(DATA_ROOT_ENV_VAR)
    if override and (
        not Path(override).is_absolute() or (root and Path(override).is_relative_to(root))
    ):
        return None
    try:
        helper = data_root() / "backends/java/SynapseJavac.class"
    except (OSError, RuntimeError, ValueError):
        return None
    return _external(helper, root, executable=False)


def find_sourcekit_lsp(root: Path | None = None) -> Path | None:
    """Check absolute POSIX PATH entries in order without invoking a launcher."""
    if os.name == "posix":
        for directory in os.environ.get("PATH", "").split(os.pathsep):
            binary = _external(Path(directory) / "sourcekit-lsp", root)
            if binary:
                return binary
    return None
