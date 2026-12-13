"""Replay shared names, re-exports and large batches in a mixed workspace."""

import argparse
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.engine.multi45 import snapshot
from synapse.core.indexing import index_workspace, references
from synapse.core.indexing.parser import parse_source
from synapse.core.watch.worker import WatchWorker


def fixture(root: Path, size: int) -> dict[str, dict[str, str]]:
    api = "def entry(): pass\n"
    sink = "class Sink:\n    def save(self): pass\n"
    bridge = "from api import entry as dispatch\n"
    files = {"api.py": api, "alt.py": api, "bridge.py": bridge, "lib.py": sink}
    for i in range(size):
        files[f"caller{i}.py"] = (
            f"from bridge import dispatch\ndef run{i}(s: Sink):\n    dispatch()\n    s.save()\n"
        )
        files[f"other{i}.ts"] = f"function call{i}() {{ entry(); save(); }}\n"
    for path, text in files.items():
        (root / path).write_text(text)
    changed = {f"caller{i}.py": files[f"caller{i}.py"] + "\n" for i in range(size)}
    return {
        "rename": {"lib.py": sink.replace("save", "send")},
        "restore": {"lib.py": sink},
        "import": {"bridge.py": bridge.replace("api", "alt")},
        "revert": {"bridge.py": bridge},
        "batch": changed,
        "undo": {name: files[name] for name in changed},
    }


def replay(root: Path, size: int, repeat: int) -> None:
    edits = fixture(root, size)
    assert not index_workspace(root, force=True).failed_files
    worker = WatchWorker(root)
    for step in range(repeat + 1):
        for state, changes in edits.items():
            for path, text in changes.items():
                (root / path).write_text(text)
            with patch.object(references, "parse_source", wraps=parse_source) as parse:
                start = time.perf_counter_ns()
                cpu = time.process_time_ns()
                result = worker.apply_batch(reindex_paths=changes, remove_paths=[])
                cpu = time.process_time_ns() - cpu
                wall = time.perf_counter_ns() - start
            assert not result.failed_files and result.indexed_files == len(changes)
            if step == 0:
                actual = snapshot(worker, "lib.py")
                with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(root.parent / state)):
                    assert not index_workspace(root, force=True).failed_files
                    assert actual == snapshot(WatchWorker(root), "lib.py"), state
            with worker.index.transaction() as db:
                targets = dict(
                    db.execute(
                        "SELECT s.file_id,count(*) FROM relations r JOIN symbols s "
                        "ON s.id=r.to_symbol_id WHERE r.kind='references' AND r.to_name='dispatch' "
                        "AND r.resolution IN ('exact','scoped') GROUP BY s.file_id"
                    ).fetchall()
                )
            assert targets == {("alt.py" if state == "import" else "api.py"): size}
            print(
                json.dumps(
                    dict(
                        step=step,
                        state=state,
                        parses=parse.call_count,
                        cpu=cpu / 1e6,
                        wall=wall / 1e6,
                        targets=targets,
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--size", type=int, default=64)
    cli.add_argument("--repeat", type=int, default=5)
    args = cli.parse_args()
    if args.size < 1 or args.repeat < 0:
        cli.error("Use a positive file count and nonnegative repeat count")
    with TemporaryDirectory() as temp:
        workspace = Path(temp).resolve() / "workspace"
        workspace.mkdir()
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(workspace.parent / "data")):
            replay(workspace, args.size, args.repeat)
