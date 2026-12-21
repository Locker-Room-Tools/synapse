"""Upgrade two workspaces from the published 0.8.0 wheel on a private macOS host."""

import asyncio
import hashlib
import os
import shutil
import sqlite3
import sys
from contextlib import AsyncExitStack, closing
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession
from tree_sitter_language_pack import cache_dir

from synapse.core.indexing import reference_extraction_fingerprint
from synapse.core.watch import read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_file_path

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.native93 import call, cli
from research.navigation.native94 import edited, matches_in, session

RELEASE = "5328467f2f7d8c6bf334f9b213fdc1f7cccab58d2046aa4d5e3786081c34a143"


def owner(root: Path, version: str) -> tuple[int, str]:
    status = read_watch_status(root)
    assert status.running and status.pid and status.shared_session, status
    assert status.writer_package_version == version, status
    assert not status.degraded
    return status.pid, status.shared_session


def fingerprint(root: Path) -> str:
    with closing(sqlite3.connect(db_file_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        return str(
            db.execute("SELECT value FROM index_meta WHERE key='reference_fingerprint'").fetchone()[
                0
            ]
        )


async def change(client: ClientSession, root: Path, key: str, value: str) -> None:
    tmp = root / "app.tmp"
    tmp.write_text(f'def entry(): return "{value}"\n')
    tmp.replace(root / "app.py")
    await edited(client, root, [key], value)


async def run(rolling: bool) -> None:
    case = "rolling" if rolling else "restart"
    base = Path.cwd() / case
    print(case)
    os.environ["SYNAPSE_DATA_DIR"] = str(base / "data")
    roots = (base / "left", base / "right")
    for root in roots:
        root.mkdir(parents=True)
        (root / "app.py").write_text(f'def entry(): return "{root.name}"\n')
    left, right = roots
    previous = Path.cwd() / "previous/bin"
    try:
        async with AsyncExitStack() as stack:
            with patch.dict(os.environ, PATH=str(previous) + os.pathsep + os.environ["PATH"]):
                old = [await stack.enter_async_context(session(root)) for root in roots]
                keys = []
                for root, client in zip(roots, old, strict=True):
                    ((_, _, key),) = await matches_in(client, root, "app.py", "entry")
                    keys.append(key)
                    await edited(client, root, [key], root.name)
            original = [owner(root, "0.8.0") for root in roots]
            assert original[0][0] == original[1][0] and original[0][1] != original[1][1]
            stale = [fingerprint(root) for root in roots]
            assert all(value != reference_extraction_fingerprint() for value in stale)
            if not rolling:
                await stack.aclose()
            assert [owner(root, "0.8.0") for root in roots] == original
            print("old sessions", original)
            conflict = cli("serve", "--workspace", left)
            print("startup", conflict.returncode, conflict.stderr.strip())
            assert (
                conflict.returncode and "Shared watch version or settings differ" in conflict.stderr
            )
            assert wait_for_watch_to_stop(left) and owner(right, "0.8.0") == original[1]
            assert [fingerprint(root) for root in roots] == stale
            if rolling:
                await change(old[1], right, keys[1], "right-old")
                assert owner(right, "0.8.0") == original[1]
            for root in roots:
                cli("watch", "stop", "--workspace", root).check_returncode()
                assert wait_for_watch_to_stop(root)
            new = [await stack.enter_async_context(session(root)) for root in roots]
            for root, client, key in zip(roots, new, keys, strict=True):
                result = await call(client, root, symbols=[key], focus="source")
                assert (
                    result["symbols"][0]["src"]["text"].strip()
                    == (root / "app.py").read_text().strip()
                ), result
                assert fingerprint(root) == reference_extraction_fingerprint()
            active = [owner(root, "0.9.0") for root in roots]
            print("new sessions", active)
            assert active[0][0] == active[1][0] != original[0][0] and active[0][1] != active[1][1]
            if rolling:
                for root, client, key in zip(roots, old, keys, strict=True):
                    rejected = await call(client, root, symbols=[key])
                    print("old request", rejected.get("error"))
                    assert "newer writer contract" in rejected.get("error", ""), rejected
            for root, client, key in zip(roots, new, keys, strict=True):
                await change(client, root, key, root.name + "-new")
                assert fingerprint(root) == reference_extraction_fingerprint()
            assert [owner(root, "0.9.0") for root in roots] == active
            print("verified", case)
    finally:
        for root in roots:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("Enable assertions and supply inputs and host label")
    inputs = Path(sys.argv[1])
    (wheel,) = (inputs / "previous").glob("*.whl")
    assert hashlib.sha256(wheel.read_bytes()).hexdigest() == RELEASE
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(Path.cwd() / "home")
    shutil.copytree(inputs / "grammars", cache, dirs_exist_ok=True)
    for rolling in (True, False):
        asyncio.run(run(rolling))
