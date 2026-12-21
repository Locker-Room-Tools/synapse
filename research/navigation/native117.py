"""Check stale-index publication through installed stdio servers on a private host."""

import asyncio
import shutil
import sqlite3
import sys
from contextlib import closing, nullcontext
from pathlib import Path
from time import monotonic

from tree_sitter_language_pack import cache_dir

from synapse.core.indexing import index_workspace, reference_extraction_fingerprint
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_file_path

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.native93 import call
from research.navigation.native94 import session


async def run(root: Path, case: str) -> None:
    root.mkdir(parents=True)
    (root / "app.py").write_text("def entrypoint(): pass\n")
    index_workspace(root)
    db = db_file_path(root)
    with closing(sqlite3.connect(db)) as seed, seed:
        seed.execute("UPDATE index_meta SET value='stale' WHERE key='reference_fingerprint'")
        (handle,) = seed.execute("SELECT handle FROM symbols WHERE name='entrypoint'").fetchone()
    uri = db.as_uri() + "?mode=ro"
    race = case in ("race", "abandoned")
    held = case in ("held", "abandoned")
    try:
        async with (
            session(root) as client,
            session(root) if race else nullcontext() as other,
            asyncio.timeout(30),
        ):
            with closing(sqlite3.connect(uri, uri=True)) as reader:
                assert reader.execute("PRAGMA journal_mode").fetchone() == ("wal",)
                if case == "closed":
                    reader.close()
                start = monotonic()
                tasks = [asyncio.create_task(call(client, root, symbols=[handle]))]
                if case != "closed":
                    while not list(db.parent.glob(".index.*.tmp")):
                        assert not tasks[0].done(), tasks[0].result()
                        await asyncio.sleep(0.01)
                    if other is not None:
                        tasks.append(asyncio.create_task(call(other, root, symbols=[handle])))
                    if not held:
                        await asyncio.sleep(1.5)
                        assert not any(task.done() for task in tasks)
                        reader.close()
                results = await asyncio.gather(*tasks)
                print(case, round(monotonic() - start, 3), [r.get("error", "ok") for r in results])
                if held:
                    assert "locked" in results[0]["error"]
                    if race:
                        assert "did not finish" in results[1]["error"]
                    assert reader.execute(
                        "SELECT value FROM index_meta WHERE key='reference_fingerprint'"
                    ).fetchone() == ("stale",)
            if held:
                results = [await call(client, root, symbols=[handle])]
            for result in results:
                assert "def entrypoint()" in result["symbols"][0]["src"]["text"], result
            with closing(sqlite3.connect(uri, uri=True)) as current:
                assert current.execute(
                    "SELECT value FROM index_meta WHERE key='reference_fingerprint'"
                ).fetchone() == (reference_extraction_fingerprint(),)
                assert current.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert not list(db.parent.glob(".index.*.tmp*"))
            print("verified", case)
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("Enable assertions and supply inputs and host label")
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(Path.cwd() / "home")
    shutil.copytree(Path(sys.argv[1]) / "grammars", cache, dirs_exist_ok=True)
    for case in ("closed", "released", "held", "race", "abandoned"):
        asyncio.run(run(Path.cwd() / case, case))
