"""Private subprocess for one POSIX stdio review session."""

import json
import os
import shutil
import signal
import stat
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import FrameType

from research.navigation.review_mcp import ReviewSession, _reply
from synapse.core.indexing.branches import clone_snapshot
from synapse.core.workspace import DEFAULT_DB_NAME

_MAX_COPY_BYTES = 128 * 1024 * 1024


def _stop(signum: int, frame: FrameType | None) -> None:
    # Let Git.run unwind and reap its separate process group.
    raise SystemExit(0)


def _seed_files(donor: Path) -> dict[Path, tuple[int, ...]]:
    if donor.parent.is_symlink() or donor.is_symlink():
        raise ValueError("Linked donor")
    files: dict[Path, tuple[int, ...]] = {}
    for name in (
        "metadata.json",
        "worktree-seed.json",
        DEFAULT_DB_NAME,
        DEFAULT_DB_NAME + "-journal",
        DEFAULT_DB_NAME + "-wal",
        DEFAULT_DB_NAME + "-shm",
    ):
        path = donor / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            if name.startswith(DEFAULT_DB_NAME + "-"):
                continue
            raise
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or name.endswith("-journal"):
            raise ValueError("Unsafe or busy donor")
        # SQLite rebuilds the WAL index privately. Never copy host locks.
        if not name.endswith("-shm"):
            files[path] = (
                info.st_dev,
                info.st_ino,
                info.st_size,
                info.st_mtime_ns,
                info.st_ctime_ns,
            )
    return files


def _private_donor(directory: str, store: Path) -> Path | None:
    """Only let SQLite open a private candidate. The seed verifier still decides reuse."""
    if not directory or os.getenv("SYNAPSE_WORKTREE_REUSE") == "0":
        return None
    donor = Path(directory)
    snapshot = store / "donor" / donor.name
    try:
        files = _seed_files(donor)
        snapshot.mkdir(parents=True)
        remaining = _MAX_COPY_BYTES
        for source, (_, _, size, _, _) in files.items():
            target = snapshot / source.name
            target.touch(mode=0o600, exist_ok=False)
            if not clone_snapshot(source, target):
                remaining -= size
                if remaining < 0:
                    return None
                # Bound a growing WAL and stop paying for an already stale candidate.
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(source, flags), "rb") as reader, target.open("wb") as writer:
                    while size:
                        chunk = reader.read(min(size, 4 * 1024 * 1024))
                        if not chunk:
                            return None
                        writer.write(chunk)
                        size -= len(chunk)
                        if size and _seed_files(donor) != files:
                            return None
        return snapshot if _seed_files(donor) == files else None
    except (OSError, ValueError):
        return None


def main() -> None:
    root, base, parent, donor = sys.argv[1:]
    signal.signal(signal.SIGTERM, _stop)
    with TemporaryDirectory(dir=parent) as store:
        os.environ.update(SYNAPSE_DATA_DIR=store, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        session = ReviewSession(Path(root), base, _private_donor(donor, Path(store)))
        for line in sys.stdin.buffer:
            page, snapshot, selectors = json.loads(line)
            answer = _reply(session, page, snapshot, selectors)
            if (Path(store) / "donor").exists():
                shutil.rmtree(Path(store) / "donor")
                session.donor = None
            print(answer, flush=True)


if __name__ == "__main__":
    main()
