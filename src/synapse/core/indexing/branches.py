"""Private, bounded snapshots for expensive Git branch transitions under WatchLock."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
from contextlib import closing, suppress
from dataclasses import dataclass
from pathlib import Path

from synapse.core.index.schema import (
    cleanup_database_files,
    prepare_database_for_replacement,
    temporary_database_path,
)
from synapse.core.indexing import worktrees
from synapse.core.indexing.crawler import hash_file, iter_source_files
from synapse.core.indexing.seed_checksum import copy_verified_rows
from synapse.core.workspace import data_dir_path, db_file_path, read_metadata

_MAX_BYTES = 128 * 1024**2
_CACHE_ERRORS = (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.SubprocessError)


def branch_ref(root: Path) -> str | None:
    """Read only the short HEAD pointer on idle polls. Detached checkouts use normal sweeps."""
    if os.getenv("SYNAPSE_BRANCH_SNAPSHOTS") == "0" or os.getenv("SYNAPSE_WORKTREE_REUSE") == "0":
        return None
    with suppress(OSError, ValueError, RuntimeError):
        directory = root / ".git"
        if directory.is_symlink() or directory.is_junction():
            return None
        if directory.is_file():
            worktrees._main_checkout(root)
            directory = worktrees._git_path(directory, b"gitdir: ")
        if (directory / "index.lock").exists():
            return None
        head = directory / "HEAD"
        if not stat.S_ISREG(head.lstat().st_mode):
            return None
        with head.open("rb") as stream:
            raw = stream.read(4096)
        if len(raw) < 4096 and raw.startswith(b"ref: refs/heads/"):
            return raw[5:].strip().decode()
    return None


def _tree(root: Path, ref: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_ALLOW_PROTOCOL="",
        GIT_NO_LAZY_FETCH="1",
        GIT_OPTIONAL_LOCKS="0",
        GIT_TERMINAL_PROMPT="0",
    )
    result = subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "rev-parse",
            "--verify",
            "--end-of-options",
            ref + "^{tree}",
        ],
        cwd=root,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=2,
    )
    tree = result.stdout.strip().decode("ascii")
    if not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", tree):
        raise ValueError("Invalid tree")
    return tree


def _label(ref: str) -> str:
    return hashlib.sha256(ref.encode()).hexdigest()[:16]


def _digest(path: Path, tree: str, stamp: dict[str, str]) -> str:
    digest = hashlib.sha256(json.dumps([tree, stamp], sort_keys=True).encode())
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class BranchSeed:
    path: Path
    ref: str
    tree: str
    stamp: dict[str, str]
    digest: str

    def stage(self, destination: Path) -> None:
        from synapse.core.cache import reject_snapshot

        original = self.path.lstat()
        shutil.copyfile(self.path, destination)
        if _digest(destination, self.tree, self.stamp) != self.digest:
            reject_snapshot(self.path, original)
            raise ValueError("Invalid branch snapshot")

    def validate(self, root: Path, files: dict[str, str]) -> None:
        # Recheck the complete working directory after any wait for SQLite readers.
        remaining = files.copy()
        for path in iter_source_files(root):
            if remaining.pop(path.relative_to(root).as_posix(), None) != hash_file(path):
                raise ValueError("Workspace changed during restoration")
        if remaining or _tree(root, self.ref) != self.tree or branch_ref(root) != self.ref:
            raise ValueError("Checkout changed during restoration")


def _find(root: Path, ref: str, tree: str, languages: list[str]) -> BranchSeed | None:
    from synapse.core.cache import BRANCH_FILE

    folder = data_dir_path(root)
    candidates = sorted(
        folder.glob(f"branch-*-{tree}-*.sqlite"),
        key=lambda p: not p.name.startswith(f"branch-{_label(ref)}-"),
    )
    for path in candidates:
        match = BRANCH_FILE.fullmatch(path.name)
        if not match:
            continue
        info = path.lstat()
        if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_BYTES:
            continue
        stamp = worktrees._compatibility(root, languages)
        stamp["logical"] = match[3]
        return BranchSeed(path, ref, tree, stamp, match[4])
    return None


def _capture(root: Path, ref: str, languages: list[str]) -> None:
    from synapse.core.cache import admit_snapshot

    database = db_file_path(root)
    if database.stat().st_size > _MAX_BYTES:
        return
    stamp = worktrees._read_stamp(root, languages)
    if not stamp or not re.fullmatch("[0-9a-f]{64}", stamp.get("logical", "")):
        return
    tree = _tree(root, ref)
    if _find(root, ref, tree, languages):
        return
    staged = temporary_database_path(database)
    try:
        if "sha256" in stamp:
            worktrees._backup(database, staged, None)
            if worktrees._digest(staged) != stamp["sha256"]:
                return
        else:
            uri = database.as_uri() + "?mode=ro"
            with closing(sqlite3.connect(staged.as_uri(), uri=True, timeout=0)) as copy:
                copy.execute("ATTACH DATABASE ? AS donor", (uri,))
                pages = copy.execute("PRAGMA donor.page_count").fetchone()[0]
                if pages * copy.execute("PRAGMA donor.page_size").fetchone()[0] > _MAX_BYTES:
                    return
                copy_verified_rows(copy, stamp["logical"])
        prepare_database_for_replacement(staged)
        if staged.stat().st_size > _MAX_BYTES:
            return
        stamp.pop("sha256", None)
        checksum = _digest(staged, tree, stamp)
        name = f"branch-{_label(ref)}-{tree}-{stamp['logical']}-{checksum}.sqlite"
        admit_snapshot(root, staged, database.with_name(name))
    finally:
        cleanup_database_files(staged)


def try_branch_switch(root: Path, previous: str, current: str) -> bool:
    """Snapshot the departing index and try an isolated restore of the destination."""
    from synapse.core.indexing.pipeline import _index_workspace

    try:
        metadata = read_metadata(root)
        directory = data_dir_path(root)
        if (
            not metadata
            or metadata.path != str(root)
            or metadata.workspace_id != directory.name
            or any(p.is_symlink() or p.is_junction() for p in (directory, directory.parent))
        ):
            return False
        tree = _tree(root, current)
        seed = _find(root, current, tree, metadata.languages)
        if seed:
            os.utime(seed.path, follow_symlinks=False)
        with suppress(*_CACHE_ERRORS):
            _capture(root, previous, metadata.languages)
        if seed is None:
            return False
        _index_workspace(root, staged=True, branch=seed)
        return True
    except _CACHE_ERRORS:
        return False
