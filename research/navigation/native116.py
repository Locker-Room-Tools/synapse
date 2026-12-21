"""Exercise first navigation and the next watch write across two offline wheels."""

import asyncio
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tree_sitter_language_pack import cache_dir

from synapse.core.indexing import reference_extraction_fingerprint
from synapse.core.watch import current_writer_provenance, read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.state import pid_is_running
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_file_path

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.host84 import install
from research.navigation.native93 import call, cli
from research.navigation.native94 import edited, session
from research.navigation.native98 import HOST, check
from research.navigation.native115 import (
    UPDATED,
    go_fixture,
    handles,
    negative_controls,
    path,
    probe,
)


def snapshot(root: Path) -> tuple[object, ...]:
    with closing(sqlite3.connect(db_file_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        return (
            db.execute("SELECT value FROM index_meta WHERE key='reference_fingerprint'").fetchone()[
                0
            ],
            db.execute("SELECT content_hash FROM files WHERE path='generic.go'").fetchone()[0],
            db.execute("SELECT * FROM symbols ORDER BY id").fetchall(),
            db.execute("SELECT * FROM relations ORDER BY id").fetchall(),
        )


def writer(root: Path) -> str:
    watch = read_watch_status(root)
    print(
        "writer", watch.pid, watch.shared_session, watch.writer_package_location, snapshot(root)[0]
    )
    assert watch.running and watch.shared_session and pid_is_running(watch.pid)
    return watch.shared_session


async def stop(root: Path) -> None:
    watch = request_watch_stop(root)
    assert wait_for_watch_to_stop(root)
    async with asyncio.timeout(10):
        while pid_is_running(watch.pid):
            await asyncio.sleep(0.1)


async def run(inputs: Path) -> None:
    base = Path.cwd()
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(base / "home") and os.environ["GOPROXY"] == "off"
    shutil.copytree(inputs / "grammars", cache, dirs_exist_ok=True)
    os.environ.update(
        GOMAXPROCS="1",
        GOMODCACHE=str(base / "modules"),
        GOCACHE=str(base / "build"),
        GOVCS="*:off",
        GONOPROXY="none",
        CGO_ENABLED="0",
    )
    sdk = Path(subprocess.check_output(["go", "env", "GOROOT"], text=True).strip()).resolve(
        strict=True
    )
    expected = reference_extraction_fingerprint()
    for case in ("fresh", "stopped", "live", "shared"):
        print(case)
        root = base / case / "go"
        go_fixture(root)
        data = root.parent / "data"
        os.environ["SYNAPSE_DATA_DIR"] = str(data)
        install(root, data / "managed/go", "v1", inputs / "synapse-go", UPDATED, HOST, sdk=sdk)
        keys: dict[str, str] = {}
        previous = ""
        sibling = root.parent / "other/go"
        try:
            if case != "fresh":
                with patch.dict(
                    os.environ, PATH=str(base / "previous/bin") + os.pathsep + os.environ["PATH"]
                ):
                    async with session(root, trust=True) as old:
                        keys = await handles(old, root)
                        for start, end in (
                            ("One", "Single"),
                            ("Argument", "Identity"),
                            ("Two", "Make"),
                        ):
                            page = await path(old, root, [keys[start], keys[end]])
                            print(start, page["status"], page["coverage"].get("unindexed-site"))
                            if start == "Two":
                                assert page["status"] == "found"
                            else:
                                assert (
                                    page["status"] == "not-found"
                                    and page["coverage"]["unindexed-site"]
                                )
                    if case == "shared":
                        go_fixture(sibling)
                        async with session(sibling) as other:
                            assert await handles(other, sibling) == keys
                        token = writer(sibling)
                        assert read_watch_status(sibling).pid == read_watch_status(root).pid
                previous = writer(root)
                assert snapshot(root)[0] != expected
                if case == "stopped":
                    await stop(root)
                elif case == "shared":
                    conflict = cli("serve", "--workspace", root)
                    print("startup", conflict.returncode, conflict.stderr.strip())
                    assert (
                        conflict.returncode
                        and "Shared watch version or settings differ" in conflict.stderr
                    )
                    assert writer(sibling) == token
                    await stop(sibling)
            async with session(root, trust=True) as client:
                if keys:
                    first = await call(
                        client,
                        root,
                        symbols=[keys["One"], keys["Single"]],
                        mode="path",
                        focus="source",
                    )
                    print("first", first.get("status"), first.get("error"))
                    assert first["status"] in ("found", "stale", "unavailable"), first
                    assert first["coverage"]["scope"] == "verified-backend-calls"
                    if first["status"] != "found":
                        assert not {"src", "nodes", "hops"}.intersection(first)
                else:
                    keys = await handles(client, root)
                active = writer(root)
                assert active != previous
                assert (
                    read_watch_status(root).writer_package_location
                    == current_writer_provenance().package_location
                )
                before = snapshot(root)
                assert before[0] == expected
                current, generation = await probe(client, root, updated=True)
                assert current == keys
                file = root / "generic.go"
                tmp = file.with_suffix(".tmp")
                tmp.write_text(file.read_text().replace("Identity[int](1)", "Identity[int](22)"))
                tmp.replace(file)
                async with asyncio.timeout(30):
                    while (after := snapshot(root))[1] == before[1]:
                        await asyncio.sleep(0.2)
                assert writer(root) == active and after[0] == expected
                await edited(client, root, [keys["Argument"]], "Identity[int](22)")
                changed, new_generation = await probe(client, root, updated=True)
                assert changed == keys and new_generation != generation and writer(root) == active
                if case == "fresh":
                    baseline = (before, after, keys)
                else:
                    assert (before, after, keys) == baseline
            assert await check(root, trust=False) == [keys["Start"], keys["Leaf"]]
            await negative_controls(root, keys)
            print("verified", case)
        finally:
            if sibling.exists():
                request_watch_stop(sibling)
            await stop(root)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("Enable assertions and supply inputs and host label")
    asyncio.run(run(Path(sys.argv[1])))
