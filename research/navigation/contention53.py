"""Measure private POSIX Git reviews while a detached watcher publishes edits."""

import argparse
import asyncio
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from research.navigation.review_mcp import ReviewWorker
from research.navigation.test_change_impact import _commit, _git
from synapse.core.index import SymbolIndex
from synapse.core.indexing import hash_source, index_workspace
from synapse.core.watch import ensure_watch_daemon, read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_dir_path, db_file_path


async def run(base: Path, rounds: int) -> None:
    root = base / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    module = root / "lib.py"
    module.write_text("def f(): return 0\n")
    (root / "test_lib.py").write_text("from lib import f\ndef test_f(): f()\n")
    (root / "other.py").write_text("".join(f"def g{i}(): return {i}\n" for i in range(120)))
    _commit(root)
    assert not index_workspace(root, force=True).failed_files
    donor = data_dir_path(root)
    index = SymbolIndex(db_file_path(root), read_only=True)

    def published() -> str:
        with index.read_session() as reads:
            return reads.all_content_hashes()["lib.py"]

    def edit(value: int) -> None:
        temp = base / "replacement"
        temp.write_text(f"def f(): return {value}\n")
        temp.replace(module)

    async def converge() -> None:
        expected = hash_source(module.read_bytes())
        async with asyncio.timeout(20):
            while published() != expected:
                await asyncio.sleep(0.05)

    async def request(worker: ReviewWorker) -> tuple[dict[str, Any], int]:
        start = time.monotonic()
        result = json.loads(await worker.request(None, None, None))
        return result, round(1000 * (time.monotonic() - start))

    async def trial(busy: bool, reuse: bool) -> None:
        worker = ReviewWorker(root, "HEAD", donor if reuse else None, str(base))
        try:
            if busy:
                task = asyncio.create_task(request(worker))
                writes = 0
                observed = {published()}
                while not task.done():
                    writes += 1
                    edit(time.monotonic_ns())
                    await asyncio.sleep(0.05)
                    observed.add(published())
                result, ms = await task
                assert result.get("rejected") == "checkout changed, restart review", result
                retry, _ = await request(worker)
                assert retry == result
                print(
                    json.dumps(
                        dict(
                            busy=True,
                            reuse=reuse,
                            ms=ms,
                            writes=writes,
                            published=len(observed) - 1,
                        )
                    ),
                    flush=True,
                )
            else:
                await converge()
                first, ms = await request(worker)
                assert first["direct"]
                second, cached = await request(worker)
                assert first == second
                print(json.dumps(dict(busy=False, reuse=reuse, ms=ms, cached=cached)), flush=True)
        finally:
            await worker.close()

    try:
        status = ensure_watch_daemon(root, poll_interval_s=1)
        assert status.running
        edit(1)
        await converge()
        for i in range(rounds):
            for reuse in (i % 2 == 0, i % 2 != 0):
                await trial(True, reuse)
                await trial(False, reuse)
                assert read_watch_status(root).pid == status.pid
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rounds", type=int, default=3)
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        os.environ.update(SYNAPSE_DATA_DIR=str(base / "host"), SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        os.environ.pop("SYNAPSE_SHARED_WATCH", None)
        os.environ.pop("SYNAPSE_WORKTREE_REUSE", None)
        asyncio.run(run(base, args.rounds))


if __name__ == "__main__":
    main()
