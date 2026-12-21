"""Exercise a managed Go SDK and legacy layouts with two unpatched installed wheels."""

import asyncio
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.host60 import inventory, selected
from research.navigation.native85 import identity, update
from research.navigation.native87 import check, prepare
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop


async def run(build: Path, base: Path) -> None:
    sdk, _ = identity(build)
    source, store, fixed = prepare(build, base, "fixed")
    root = source.parent
    previous = inventory(fixed)
    old = build / "old-server/bin/python"
    new = build / "new-server/bin/python"

    async def launch(label: str, expected: str = "verified", *, python: Path = new) -> None:
        print("start", label)
        await check(python, root, expected)
        print("passed", label, expected)

    try:
        await launch("fixed")
        update(build, root, store, "first", "v1")
        await launch("legacy-v1")
        original = inventory(store / "v1")
        update(build, root, store, "second", "v2", sdk)
        active = store / "v2"
        bound = inventory(active)
        assert selected(store) == active
        await launch("old-unset", "gap", python=old)
        await launch("new-unset")
        with patch.dict(os.environ, GOROOT=str(base / "absent")):
            await launch("new-stale")
            await launch("restart-stale")
        with patch.dict(os.environ, GOROOT=str(sdk)):
            await launch("old-scoped", python=old)
            for label, value in (
                ("missing", None),
                ("malformed", b"relative"),
                ("local", str(root).encode()),
            ):
                data = base / label
                copy = data / "managed/go"
                shutil.copytree(store, copy)
                record = copy / "v2/goroot"
                record.unlink()
                if value is not None:
                    record.write_bytes(value)
                with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(data)):
                    try:
                        await launch(label, "verified" if value is None else "structural")
                    finally:
                        request_watch_stop(root)
                        assert wait_for_watch_to_stop(root)
        update(build, root, store, "first", "v1")
        assert selected(store) == store / "v1"
        await launch("rollback")
        update(build, root, store, "second", "v2", sdk)
        assert selected(store) == active
        await launch("reactivated")
        assert inventory(fixed) == previous
        assert inventory(store / "v1") == original and inventory(active) == bound
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory(dir="/tmp") as tmp, patch.dict(os.environ):
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
