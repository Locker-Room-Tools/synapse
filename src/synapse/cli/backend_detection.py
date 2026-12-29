"""Discover project manifest names without opening them or probing a backend."""

import stat
from pathlib import Path

from synapse.core.config import active_ignore_matcher, project_config_path, synapseignore_path
from synapse.core.watch import project_manifest_family

_ENTRY_LIMIT = 20_000
_MANIFEST_LIMIT = 20


def _check_ignore_inputs(root: Path) -> None:
    config = project_config_path(root)
    for path in (synapseignore_path(root), config.parent, config):
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if path == config.parent:
            safe = stat.S_ISDIR(info.st_mode) and not path.is_junction()
        else:
            safe = stat.S_ISREG(info.st_mode) and info.st_nlink == 1
        if not safe:
            name = path.relative_to(root).as_posix()
            raise ValueError(f"Expected an unlinked workspace ignore input: {name!r}")


def discover_backend_manifests(root: Path) -> tuple[dict[str, list[str]], bool]:
    """Return candidates grouped by family and whether the scan was incomplete."""
    _check_ignore_inputs(root)
    matcher = active_ignore_matcher(root)
    candidates: dict[str, list[str]] = {}
    remaining = _ENTRY_LIMIT
    found = 0
    partial = False

    def unreadable(_error: OSError) -> None:
        nonlocal partial
        partial = True

    for directory, dirs, files in root.walk(on_error=unreadable):
        remaining -= len(dirs) + len(files)
        if remaining < 0:
            return candidates, True
        if directory != root and (".git" in files or ".git" in dirs):
            # A nested checkout may have a Git administrative directory outside this root.
            dirs.clear()
            continue
        parent = directory.relative_to(root)
        dirs[:] = sorted(
            name
            for name in dirs
            if not (directory / name).is_junction()
            and not (name == "venv" and (directory / name / "pyvenv.cfg").is_symlink())
            and not matcher.ignores_child(parent.parts, name)
        )
        for name in sorted(files):
            if matcher.ignores_child(parent.parts, name, is_dir=False):
                continue
            try:
                family = project_manifest_family(name)
            except KeyError:
                continue
            if parent.parts and family not in {"go", "csharp"}:
                continue
            try:
                info = (directory / name).lstat()
            except OSError:
                partial = True
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            if found == _MANIFEST_LIMIT:
                return candidates, True
            candidates.setdefault(family, []).append((parent / name).as_posix())
            found += 1
    return candidates, partial
