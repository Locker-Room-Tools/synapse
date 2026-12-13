"""File discovery and hashing for incremental indexing."""

import hashlib
import os
from collections.abc import Iterator
from pathlib import Path

from synapse.core.config import active_ignore_matcher

# Canonical definition lives beside the verified window reads it must agree with.
from synapse.core.index.source import hash_source as hash_source
from synapse.core.languages import detect_language


def _is_linked_worktree(directory: Path) -> bool:
    marker = directory / ".git"
    if not marker.is_file() or marker.is_symlink():
        return False
    try:
        with marker.open("rb") as stream:
            line = stream.readline(8192)
        if not line.startswith(b"gitdir: ") or len(line) == 8192:
            return False
        admin = directory / os.fsdecode(line[8:].rstrip(b"\r\n"))
        # Linked worktrees have a common repository and a per-checkout backlink.
        return (admin / "commondir").is_file() and (admin / "gitdir").is_file()
    except (OSError, ValueError):
        return False


def iter_source_files(root: Path, *, path_scope: str | None = None) -> Iterator[Path]:
    """Yield source files, optionally below an exact workspace-relative file or directory."""
    for path, _, _ in iter_source_entries(root, path_scope=path_scope):
        yield path


def iter_source_entries(
    root: Path, *, path_scope: str | None = None, max_entries: int | None = None
) -> Iterator[tuple[Path, str, str]]:
    """Yield the absolute path, workspace-relative POSIX path and detected language."""
    normalized_root = root.resolve()
    root_depth = len(normalized_root.parts)
    matcher = active_ignore_matcher(normalized_root)
    scope_parts = tuple(path_scope.split("/")) if path_scope else ()

    def require_complete(error: OSError) -> None:
        raise error

    for current_root, dir_names, file_names in os.walk(
        normalized_root, topdown=True, onerror=require_complete if max_entries is not None else None
    ):
        if max_entries is not None:
            max_entries -= len(dir_names) + len(file_names)
            if max_entries < 0:
                raise OverflowError("Source discovery exceeded the entry limit")
        directory = Path(current_root)
        if ".git" in file_names and directory != normalized_root and _is_linked_worktree(directory):
            dir_names.clear()
            continue
        parent_parts = directory.parts[root_depth:]
        depth = len(parent_parts)
        if depth < len(scope_parts):
            name = scope_parts[depth]
            dir_names[:] = [name] if name in dir_names else []
            file_names = [name] if depth + 1 == len(scope_parts) and name in file_names else []
        dir_names[:] = sorted(
            name for name in dir_names if not matcher.ignores_child(parent_parts, name)
        )
        for file_name in sorted(file_names):
            if matcher.ignores_child(parent_parts, file_name, is_dir=False):
                continue
            path = directory / file_name
            language = detect_language(path)
            if language is not None:
                yield path, "/".join((*parent_parts, file_name)), language


def hash_file(path: Path) -> str:
    """Return a stable content hash for a file."""
    digest = hashlib.sha256()

    with path.open("rb") as file_handle:
        while chunk := file_handle.read(8192):
            digest.update(chunk)
    return digest.hexdigest()
