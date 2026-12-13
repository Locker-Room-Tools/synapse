"""Exercise a real events daemon through two checkouts, a rebase and generation."""

import os
import subprocess
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from research.engine.worktree_seed import verify
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.watch import ensure_watch_daemon, read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_file_path


def run(root: Path) -> None:
    root.mkdir()

    def git(*args: str) -> None:
        subprocess.run(
            [
                "git",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "user.name=Replay",
                "-c",
                "user.email=local@example.org",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=root,
            check=True,
        )

    def write(prefix: str, numbers: range) -> None:
        for i in numbers:
            (root / f"part{i}.py").write_text(f"def {prefix}_{i}(): return {i}\n")

    git("init", "-q", "-b", "main")
    write("original", range(250))
    git("add", ".")
    git("commit", "-qm", "base")
    git("branch", "feature")
    write("upstream", range(100))
    git("commit", "-qam", "main")
    git("checkout", "-q", "feature")
    write("feature", range(100, 200))
    git("commit", "-qam", "feature")
    index_workspace(root)
    index = SymbolIndex(db_file_path(root), read_only=True)

    def check(label: str, started: float) -> None:
        deadline = started + 20
        while time.monotonic() < deadline:
            status = read_watch_status(root)
            assert status.running and status.backend == "events" and not status.degraded, status
            with index.read_session() as reads:
                expected = {p.name: p.read_text().split("(")[0][4:] for p in root.glob("*.py")}
                actual = dict(reads.connection.execute("SELECT file_path, name FROM symbols"))
            if actual == expected and not status.needs_reconcile:
                print(
                    label,
                    len(expected),
                    round(1000 * (time.monotonic() - started), 1),
                    "ms",
                    flush=True,
                )
                return
            time.sleep(0.02)
        raise TimeoutError(label)

    try:
        assert ensure_watch_daemon(root, poll_interval_s=10).backend == "events"
        for command in [
            ("checkout", "-q", "main"),
            ("checkout", "-q", "feature"),
            ("rebase", "-q", "main"),
        ]:
            start = time.monotonic()
            git(*command)
            check(" ".join(command), start)
        start = time.monotonic()
        write("generated", range(200, 500))
        for i in range(50):
            (root / f"part{i}.py").unlink()
        check("generation", start)
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    actual = verify(root)
    with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(root.parent / "clean")):
        index_workspace(root, force=True)
        assert actual == verify(root)
    print("Clean build matches")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        os.environ.update(
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="0",
            SYNAPSE_WATCH_EVENTS="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        )
        run(base / "repo")
