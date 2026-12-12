"""Private, verified SQLite snapshots for new Git linked worktrees."""

import hashlib
import json
import os
import sqlite3
import stat
from contextlib import closing, suppress
from itertools import islice
from pathlib import Path
from time import monotonic

from synapse.core.index.schema import cleanup_database_files
from synapse.core.indexing.crawler import hash_file, iter_source_files
from synapse.core.indexing.references import (
    REFERENCE_FINGERPRINT_KEY,
    reference_extraction_fingerprint,
)
from synapse.core.languages import grammar_fingerprint
from synapse.core.workspace import (
    atomic_write_text,
    data_dir_path,
    db_file_path,
    read_metadata,
    workspace_id,
)

_STAMP = "worktree-seed.json"


def _git_path(pointer: Path, prefix: bytes = b"") -> Path:
    if not stat.S_ISREG(pointer.lstat().st_mode):
        raise ValueError("Invalid Git pointer")
    with pointer.open("rb") as stream:
        text = stream.read(8192)
    if len(text) == 8192 or not text.startswith(prefix):
        raise ValueError("Invalid Git pointer")
    value = text[len(prefix) :].rstrip(b"\r\n")
    if not value or b"\n" in value or b"\r" in value:
        raise ValueError("Invalid Git path")
    return (pointer.parent / os.fsdecode(value)).resolve(strict=True)


def _main_checkout(root: Path) -> Path:
    marker = root / ".git"
    admin = _git_path(marker, b"gitdir: ")
    common = _git_path(admin / "commondir")
    if (
        common.name != ".git"
        or admin.parent != common / "worktrees"
        or _git_path(admin / "gitdir") != marker
        or common.parent == root
    ):
        raise ValueError("Not a reciprocal linked worktree")
    return common.parent


def _digest(database: Path) -> str:
    """Hash every page, normalizing only fields changed by backup and WAL transitions."""
    with database.open("rb") as stream:
        header = bytearray(stream.read(100))
        if len(header) != 100:
            raise ValueError("Incomplete SQLite header")
        # Journal versions, change counter, schema cookie, version-valid-for and SQLite version.
        for start, end in ((18, 20), (24, 28), (40, 44), (92, 100)):
            header[start:end] = bytes(end - start)
        digest = hashlib.sha256(header)
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def certify_build(root: Path, database: Path, languages: list[str]) -> None:
    """Only a successful private build from scratch may establish a donor checksum."""
    if not languages or os.getenv("SYNAPSE_WORKTREE_REUSE") == "0" or not (root / ".git").is_dir():
        return
    with suppress(OSError, ValueError, RuntimeError):
        stamp = {
            "workspace": workspace_id(root),
            "extraction": reference_extraction_fingerprint(),
            "grammars": grammar_fingerprint(languages),
            "sha256": _digest(database),
        }
        atomic_write_text(data_dir_path(root) / _STAMP, json.dumps(stamp) + "\n")


def _worth_copying(donor: sqlite3.Connection, root: Path) -> bool:
    """Reject obvious divergence cheaply. The full target scan remains authoritative."""
    sample = list(islice(iter_source_files(root), 16))
    if not sample:
        return False
    if len(sample) < 16 and donor.execute("SELECT COUNT(*) FROM files").fetchone()[0] > 2 * len(
        sample
    ):
        return False
    shared = 0
    for path in sample:
        row = donor.execute(
            "SELECT content_hash FROM files WHERE path=?", (path.relative_to(root).as_posix(),)
        ).fetchone()
        if row and row[0] == hash_file(path):
            shared += 1
    return shared > 0 and (len(sample) < 16 or shared * 2 >= len(sample))


def _backup(source: Path, target: Path, root: Path) -> None:
    deadline = monotonic() + 30

    def progress(status: int, remaining: int, total: int) -> None:
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or monotonic() > deadline:
            raise sqlite3.OperationalError("Donor unavailable")

    with (
        closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=0)) as donor,
        closing(sqlite3.connect(target)) as copy,
    ):
        donor.execute("BEGIN")
        fingerprint = donor.execute(
            "SELECT value FROM index_meta WHERE key=?", (REFERENCE_FINGERPRINT_KEY,)
        ).fetchone()
        if fingerprint != (reference_extraction_fingerprint(),):
            raise ValueError("Incompatible index")
        if not _worth_copying(donor, root):
            raise ValueError("Checkouts have too few matching files")
        donor.backup(copy, pages=512, progress=progress)


def seed_worktree(root: Path, staging: Path) -> bool:
    """Copy only a known clean main checkout. Never write the live target database."""
    if os.getenv("SYNAPSE_WORKTREE_REUSE") == "0" or not (root / ".git").is_file():
        return False
    try:
        main = _main_checkout(root)
        source = db_file_path(main)
        directory = source.parent
        for path in (directory.parent, directory):
            if path.is_symlink() or path.is_junction():
                return False
        for path in (source, directory / _STAMP, directory / "metadata.json"):
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return False
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = source.with_name(source.name + suffix)
            with suppress(FileNotFoundError):
                info = sidecar.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    return False
        metadata = read_metadata(main)
        if not metadata or metadata.path != str(main) or metadata.workspace_id != directory.name:
            return False
        stamp = json.loads((directory / _STAMP).read_text(encoding="utf-8"))
        if (
            not isinstance(stamp, dict)
            or stamp.get("workspace") != directory.name
            or stamp.get("extraction") != reference_extraction_fingerprint()
            or stamp.get("grammars") != grammar_fingerprint(metadata.languages)
        ):
            return False
        _backup(source, staging, root)
        if _digest(staging) != stamp.get("sha256") or _main_checkout(root) != main:
            raise ValueError("Unverified snapshot")
        return True
    except (OSError, sqlite3.Error, ValueError, RuntimeError):
        cleanup_database_files(staging)
        staging.touch(mode=0o600, exist_ok=False)
        return False
