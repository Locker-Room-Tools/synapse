"""Private subprocess for one POSIX stdio review session."""

import json
import os
import signal
import stat
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import FrameType

from research.navigation.review_mcp import ReviewSession, _reply
from synapse.core.workspace import DEFAULT_DB_NAME


def _stop(signum: int, frame: FrameType | None) -> None:
    # Let Git.run unwind and reap its separate process group.
    raise SystemExit(0)


def _wal_donor(directory: str) -> Path | None:
    """Avoid pinning a rollback-journal reader while the host enters WAL."""
    if not directory:
        return None
    donor = Path(directory)
    source = donor / DEFAULT_DB_NAME
    try:
        if donor.parent.is_symlink() or donor.is_symlink():
            return None
        info = source.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return None
        with source.open("rb") as stream:
            # SQLite read and write versions are both 2 for WAL.
            return donor if stream.read(20)[18:] == b"\x02\x02" else None
    except OSError:
        return None


def main() -> None:
    root, base, parent, donor = sys.argv[1:]
    signal.signal(signal.SIGTERM, _stop)
    with TemporaryDirectory(dir=parent) as store:
        os.environ.update(SYNAPSE_DATA_DIR=store, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        session = ReviewSession(Path(root), base, _wal_donor(donor))
        for line in sys.stdin.buffer:
            page, snapshot, selectors = json.loads(line)
            print(_reply(session, page, snapshot, selectors), flush=True)


if __name__ == "__main__":
    main()
