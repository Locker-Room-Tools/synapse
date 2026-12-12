"""Measure one watch replay on a disposable copy of VS Code base + editor."""

import argparse
import json
import os
import resource
import shutil
import tempfile
from pathlib import Path
from time import perf_counter, process_time

from research.engine.cycle5 import graph, phases
from research.engine.incremental import map_digest
from synapse.core.indexing import index_workspace
from synapse.core.watch.worker import WatchWorker
from synapse.core.workspace import db_path

EDITS = (
    ("base/browser/animatedValue.ts", b"nowMs >= this", b"nowMs <= this"),
    ("base/browser/animationSync.ts", b"animation.startTime = 0", b"animation.startTime = 1"),
    ("base/browser/mouseEvent.ts", b"e.button === 0", b"e.button === 1"),
    ("base/browser/pixelRatio.ts", b"devicePixelRatio || 1", b"devicePixelRatio || 2"),
)


SCREEN_READER = "editor/browser/controller/editContext/native/screenReaderContent"
CROSS_FILE_EDITS = (
    (SCREEN_READER + "Rich.ts", b"getActiveWindow", b"getActiveDocument"),
    (SCREEN_READER + "Simple.ts", b"getActiveWindow", b"mainWindow"),
)


def retarget(content: bytes, before: bytes, after: bytes) -> bytes:
    assert content.count(before + b"().document") == 4
    if after == b"mainWindow":
        content = content.replace(
            b", getActiveWindow } from '../../../../../base/browser/dom.js';",
            b" } from '../../../../../base/browser/dom.js';\n"
            b"import { mainWindow } from '../../../../../base/browser/window.js';",
        )
        assert b"import { mainWindow }" in content
        return content.replace(before + b"()", after)
    return content.replace(before + b"().document", after + b"()").replace(before, after)


def replay(
    root: Path, seed: Path, verify: bool, declarations: bool = False, cross_file: bool = False
) -> None:
    database = db_path(root)
    if not seed.exists():
        assert not index_workspace(root, force=True).failed_files
        shutil.copy2(database, seed)
        print(json.dumps(dict(graph=graph(database), repo_map=map_digest(database))))
        return
    database.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(seed, database)
    original: dict[str, bytes] = {}
    cases = CROSS_FILE_EDITS if cross_file else EDITS
    for path, _, _ in cases:
        target = root / path
        if target.resolve() != target or not target.is_file():
            raise ValueError(f"Expected regular file within the copy: {path}")
        original[path] = target.read_bytes()
    worker = WatchWorker(root)
    for count in (1, len(cases)):
        edits = cases[:count]
        paths = [path for path, _, _ in edits]
        for forward in (True, False):
            for path, before, after in edits:
                content = original[path]
                if forward and cross_file:
                    content = retarget(content, before, after)
                elif forward and declarations:
                    name = f"watchProbe_{Path(path).stem}"
                    content += (
                        f"\nexport function {name}(n: number): number {{ "
                        f"return n > 0 ? {name}(n - 1) : 0; }}\n"
                    ).encode()
                elif forward:
                    assert before in content
                    content = content.replace(before, after, 1)
                (root / path).write_bytes(content)
            with phases(True) as costs:
                start, cpu = perf_counter(), process_time()
                result = worker.apply_batch(reindex_paths=paths, remove_paths=[])
                elapsed, used = perf_counter() - start, process_time() - cpu
            assert result.indexed_files == count and not result.failed_files
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            snapshot = graph(database), map_digest(database)
            print(
                json.dumps(
                    dict(
                        files=count,
                        forward=forward,
                        wall=elapsed,
                        cpu=used,
                        rss=peak,
                        phases_us=costs,
                        graph=snapshot[0],
                        repo_map=snapshot[1],
                    )
                ),
                flush=True,
            )
            if verify:
                assert not index_workspace(root, force=True).failed_files
                assert (graph(database), map_digest(database)) == snapshot


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument(
        "seed", type=Path, help="Create seed on first run, replay on subsequent runs"
    )
    parser.add_argument("--verify", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cross-file", action="store_true", help="Retarget calls and switch imports")
    mode.add_argument(
        "--declarations", action="store_true", help="Add and delete exported recursive functions"
    )
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    with tempfile.TemporaryDirectory() as temp:
        os.environ["SYNAPSE_DATA_DIR"] = str(Path(temp) / "data")
        os.environ["SYNAPSE_NO_IGNORE_BOOTSTRAP"] = "1"
        root = shutil.copytree(args.corpus, Path(temp) / "tree", symlinks=True).resolve()
        replay(root, args.seed, args.verify, args.declarations, args.cross_file)


if __name__ == "__main__":
    main()
