"""Private subprocess for one POSIX stdio review session."""

import json
import os
import signal
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import FrameType

from research.navigation.review_mcp import ReviewSession, _reply


def _stop(signum: int, frame: FrameType | None) -> None:
    # Let Git.run unwind and reap its separate process group.
    raise SystemExit(0)


def main() -> None:
    root, base, parent, donor = sys.argv[1:]
    signal.signal(signal.SIGTERM, _stop)
    with TemporaryDirectory(dir=parent) as store:
        os.environ.update(SYNAPSE_DATA_DIR=store, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        session = ReviewSession(Path(root), base, Path(donor) if donor else None)
        for line in sys.stdin.buffer:
            page, snapshot, selectors = json.loads(line)
            print(_reply(session, page, snapshot, selectors), flush=True)


if __name__ == "__main__":
    main()
