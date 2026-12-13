"""Verified private SQLite snapshots for linked worktrees and shared watch startup."""

import hashlib
import json
import os
import sqlite3
import stat
import sys
from contextlib import closing, suppress
from itertools import islice
from pathlib import Path
from time import monotonic

from synapse.core.index.contract import SCHEMA_VERSION
from synapse.core.index.schema import cleanup_database_files
from synapse.core.indexing.crawler import hash_file, iter_source_files
from synapse.core.indexing.references import (
    REFERENCE_FINGERPRINT_KEY,
    reference_extraction_fingerprint,
)
from synapse.core.indexing.seed_checksum import (
    copy_verified_rows,
    initial_checksum,
    update_checksum,
)
from synapse.core.languages import grammar_fingerprint
from synapse.core.models import RelationKind
from synapse.core.workspace import (
    DEFAULT_DB_NAME,
    atomic_write_text,
    data_dir_path,
    data_root,
    db_file_path,
    read_metadata,
    read_metadata_file,
    shared_watch_enabled,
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


def _compatibility(root: Path, languages: list[str]) -> dict[str, str]:
    return {
        "workspace": workspace_id(root),
        "extraction": reference_extraction_fingerprint(),
        "grammars": grammar_fingerprint(languages),
    }


def _read_stamp(
    root: Path, languages: list[str], *, directory: Path | None = None
) -> dict[str, str] | None:
    path = (directory or data_dir_path(root)) / _STAMP
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return None
    stamp = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(stamp, dict) or not all(isinstance(v, str) for v in stamp.values()):
        return None
    for key, value in _compatibility(root, languages).items():
        if stamp.get(key) != value:
            return None
    return stamp


def _can_certify(root: Path) -> bool:
    marker = root / ".git"
    if marker.is_dir():
        return True
    if marker.is_file() and os.getenv("SYNAPSE_BRANCH_SNAPSHOTS") != "0":
        with suppress(OSError, ValueError, RuntimeError):
            _main_checkout(root)
            return True
    return False


def certify_build(root: Path, database: Path, languages: list[str]) -> None:
    """Only a complete private build from scratch or a verified seed establishes evidence."""
    if not languages or os.getenv("SYNAPSE_WORKTREE_REUSE") == "0" or not _can_certify(root):
        return
    with suppress(OSError, ValueError, RuntimeError):
        stamp = _compatibility(root, languages)
        if (root / ".git").is_dir():
            stamp["sha256"] = _digest(database)
        with suppress(sqlite3.Error):
            stamp["logical"] = initial_checksum(database)
        if "logical" in stamp or "sha256" in stamp:
            publish_seed_stamp(root, stamp)


def publish_seed_stamp(root: Path, stamp: dict[str, str] | None) -> None:
    """Publish only after a successful commit. Missing or stale evidence is a cache miss."""
    if stamp is not None:
        with suppress(OSError):
            atomic_write_text(data_dir_path(root) / _STAMP, json.dumps(stamp) + "\n")


def prepare_seed_stamp(
    root: Path,
    writer: sqlite3.Connection,
    paths: set[str],
    languages: list[str],
) -> dict[str, str] | None:
    """Advance an existing clean-build checksum under the writer transaction."""
    if not paths or not writer.in_transaction or os.getenv("SYNAPSE_WORKTREE_REUSE") == "0":
        return None
    with suppress(OSError, ValueError, RuntimeError, sqlite3.Error):
        if not _can_certify(root):
            return None
        stamp = _read_stamp(root, languages)
        if stamp is None:
            # Metadata still describes the last commit. Validate its grammar set
            # before advancing evidence across language additions or removals.
            prior = read_metadata(root)
            if not prior or prior.path != str(root) or prior.languages == languages:
                return None
            stamp = _read_stamp(root, prior.languages)
            if stamp is None:
                return None
            stamp["grammars"] = grammar_fingerprint(languages)
        if "logical" not in stamp:
            return None
        stamp["logical"] = update_checksum(db_file_path(root), writer, paths, stamp["logical"])
        stamp.pop("sha256", None)
        return stamp
    return None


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


def _expensive_removals(copy: sqlite3.Connection, root: Path) -> bool:
    """Estimate reparse work before importing rows from an incremental donor."""
    remaining = {row[0] for row in copy.execute("SELECT path FROM donor.files")}
    # Walk only known directories. Never open a path supplied by an unverified
    # donor. The final crawl still applies all ignore rules and checks contents.
    folders: set[str] = set()
    for path in remaining:
        if not isinstance(path, str):
            raise ValueError("Invalid donor path")
        parent = path.rpartition("/")[0]
        while parent and parent not in folders:
            folders.add(parent)
            parent = parent.rpartition("/")[0]
    for folder, dirs, files in os.walk(root):
        relative = Path(folder).relative_to(root).as_posix()
        prefix = "" if relative == "." else relative + "/"
        dirs[:] = [name for name in dirs if prefix + name in folders]
        remaining.difference_update(prefix + name for name in files)
    if not remaining:
        return False

    # A moved declaration invalidates references by name, including ambiguous
    # sites. Weight each affected file by its relation rows and count it once.
    affected: int = copy.execute(
        """
        WITH removed AS (
            SELECT name, qualified_name FROM donor.symbols
            WHERE file_id IN (SELECT value FROM json_each(?))
        )
        SELECT count(*) FROM donor.relations WHERE file_id IN (
            SELECT file_id FROM donor.relations WHERE likely(kind = ?) AND to_name IN (
                SELECT name FROM removed UNION SELECT qualified_name FROM removed
            )
        )
        """,
        (json.dumps(list(remaining)), str(RelationKind.REFERENCES)),
    ).fetchone()[0]
    total: int = copy.execute("SELECT count(*) FROM donor.relations").fetchone()[0]
    # The logical copy already rebuilds all secondary indexes and FTS.
    return total > 0 and affected * 100 >= total * 60


def _validate_donor(donor: sqlite3.Connection, root: Path | None) -> None:
    fingerprint = donor.execute(
        "SELECT value FROM index_meta WHERE key=?", (REFERENCE_FINGERPRINT_KEY,)
    ).fetchone()
    if fingerprint != (reference_extraction_fingerprint(),):
        raise ValueError("Incompatible index")
    if root is not None and not _worth_copying(donor, root):
        raise ValueError("Checkouts have too few matching files")


def _backup(source: Path, target: Path, root: Path | None) -> None:
    deadline = monotonic() + 30

    def progress(status: int, remaining: int, total: int) -> None:
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or monotonic() > deadline:
            raise sqlite3.OperationalError("Donor unavailable")

    with (
        closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=0)) as donor,
        closing(sqlite3.connect(target)) as copy,
    ):
        donor.execute("BEGIN")
        _validate_donor(donor, root)
        donor.backup(copy, pages=512, progress=progress)


def seed_worktree(root: Path, staging: Path) -> bool:
    """Import a verified main-checkout snapshot into the private staging file."""
    if os.getenv("SYNAPSE_WORKTREE_REUSE") == "0" or not (root / ".git").is_file():
        return False
    try:
        main = _main_checkout(root)
    except (OSError, ValueError, RuntimeError):
        return False
    return _copy_seed(root, main, data_dir_path(main), staging)


def copy_workspace_seed(root: Path, directory: Path, staging: Path) -> bool:
    """Copy a certified index for the same checkout into a new private file.

    Reconcile the copy with the filesystem before querying it. Never reuse
    a caller-supplied existing destination, even when the donor is absent.
    """
    if os.getenv("SYNAPSE_WORKTREE_REUSE") == "0":
        return False
    staging.touch(mode=0o600, exist_ok=False)
    if _copy_seed(root, root, directory, staging):
        return True
    cleanup_database_files(staging)
    return False


def _copy_seed(root: Path, main: Path, directory: Path, staging: Path) -> bool:
    try:
        source = directory / DEFAULT_DB_NAME
        for path in (directory.parent, directory):
            if path.is_symlink() or path.is_junction():
                return False
        for path in (source, directory / "metadata.json"):
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return False
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = source.with_name(source.name + suffix)
            with suppress(FileNotFoundError):
                info = sidecar.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    return False
        metadata = read_metadata_file(directory / "metadata.json")
        if (
            not metadata
            or metadata.path != str(main)
            or metadata.workspace_id != workspace_id(main)
            or directory.name != metadata.workspace_id
        ):
            return False
        stamp = _read_stamp(main, metadata.languages, directory=directory)
        if stamp is None:
            return False
        if "sha256" in stamp:
            _backup(source, staging, root)
            if _digest(staging) != stamp["sha256"]:
                raise ValueError("Unverified snapshot")
        elif "logical" in stamp:
            with closing(sqlite3.connect(staging.as_uri(), uri=True, timeout=0)) as copy:
                copy.execute("ATTACH DATABASE ? AS donor", (source.as_uri() + "?mode=ro",))
                if not _worth_copying(copy, root) or _expensive_removals(copy, root):
                    return False
                copy_verified_rows(copy, stamp["logical"])
        else:
            return False
        if root != main and _main_checkout(root) != main:
            raise ValueError("Unverified snapshot")
        return True
    except (OSError, sqlite3.Error, ValueError, RuntimeError):
        cleanup_database_files(staging)
        staging.touch(mode=0o600, exist_ok=False)
        return False


def _reflink(source: Path, staging: Path) -> None:
    """Require a private copy-on-write file. Never fall back to a full copy or hard link."""
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Invalid source index")
        if sys.platform == "darwin":
            import ctypes

            clone = ctypes.CDLL(None, use_errno=True).fclonefileat
            staging.unlink()
            if clone(fd, -2, os.fsencode(staging), 0):  # AT_FDCWD, absolute destination
                raise OSError(ctypes.get_errno(), "Cannot clone index")
            staging.chmod(0o600)
        elif sys.platform == "linux":
            import fcntl

            with staging.open("r+b") as output:
                fcntl.ioctl(output, fcntl.FICLONE, fd)
        else:
            raise OSError("Unsupported filesystem")
    finally:
        os.close(fd)


def seed_shared_store(root: Path, staging: Path) -> bool:
    """Reuse only a certified, self-contained index from the PID-only store."""
    if not shared_watch_enabled() or os.getenv("SYNAPSE_WORKTREE_REUSE") == "0":
        return False
    directory = data_root() / "workspaces" / workspace_id(root)
    source = directory / DEFAULT_DB_NAME
    try:
        if not directory.is_dir() or directory.parent.is_symlink() or directory.is_symlink():
            return False
        metadata_path = directory / "metadata.json"
        info = metadata_path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return False
        metadata = read_metadata_file(metadata_path)
        if not metadata or metadata.path != str(root) or metadata.workspace_id != directory.name:
            return False
        stamp = _read_stamp(root, metadata.languages, directory=directory)
        if not stamp or "sha256" not in stamp:
            return False
        if any(
            os.path.lexists(directory / name)
            for name in ("watch.lock", "watch-handoff.lock", "watch.journal")
        ):
            return False
        if any(os.path.lexists(str(source) + suffix) for suffix in ("-wal", "-shm", "-journal")):
            return False
        _reflink(source, staging)
        if _digest(staging) != stamp["sha256"]:
            raise ValueError("Unverified snapshot")
        with closing(sqlite3.connect(staging.as_uri() + "?immutable=1", uri=True)) as copy:
            if copy.execute("PRAGMA user_version").fetchone() != (SCHEMA_VERSION,):
                raise ValueError("Incompatible schema")
            _validate_donor(copy, root)
        return True
    except (OSError, sqlite3.Error, ValueError, RuntimeError, AttributeError):
        cleanup_database_files(staging)
        staging.touch(mode=0o600, exist_ok=False)
        return False
