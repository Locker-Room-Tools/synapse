"""Replay small edits on one local VS Code base + editor archive under two builds."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter, process_time

from research.engine.cycle5 import graph, phases, probe
from synapse.core.index import SymbolIndex, load_repo_map
from synapse.core.indexing import IndexStats, index_workspace
from synapse.core.watch.worker import WatchBatchResult, WatchWorker
from synapse.core.workspace import db_path


def map_digest(database: Path) -> str:
    with SymbolIndex(database).read_session() as reads:
        stored = load_repo_map(reads)
        assert stored is not None
        return hashlib.sha256(repr(stored).encode()).hexdigest()


def measure(root: Path, verify_forced: bool = False) -> None:
    edit = Path("base/browser/animatedValue.ts")
    target = root / edit
    addition = probe(root, edit)
    original = target.read_bytes()
    body = original.replace(b"nowMs >= this", b"nowMs <= this")
    assert body != original and len(body) == len(original)
    seed = root.parent / "seed.sqlite"
    database = db_path(root)
    if not seed.exists():
        assert not index_workspace(root, force=True).failed_files
        shutil.copy2(database, seed)
    else:
        shutil.copy2(seed, database)
    observed: dict[bytes, tuple[str, str]] = {}
    try:
        for step, content in (
            ("noop", original),
            ("body", body),
            ("watch_body", original),
            ("addition", original + addition),
            ("watch_addition", original),
        ):
            if step != "noop":
                target.write_bytes(content)
            with phases(True) as costs:
                start, cpu = perf_counter(), process_time()
                result: IndexStats | WatchBatchResult
                if step.startswith("watch"):
                    result = WatchWorker(root).apply_batch(
                        reindex_paths=[edit.as_posix()], remove_paths=[]
                    )
                else:
                    result = index_workspace(root)
                elapsed, used = perf_counter() - start, process_time() - cpu
            assert result.indexed_files == int(step != "noop") and not result.failed_files
            snapshot = graph(database), map_digest(database)
            assert observed.setdefault(content, snapshot) == snapshot
            print(
                json.dumps(
                    dict(
                        step=step,
                        wall=elapsed,
                        cpu=used,
                        phases_us=costs,
                        rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                        db_bytes=database.stat().st_size,
                        graph=snapshot[0],
                        repo_map=snapshot[1],
                    )
                ),
                flush=True,
            )
        if verify_forced:
            for content, expected in observed.items():
                target.write_bytes(content)
                assert not index_workspace(root, force=True).failed_files
                assert (graph(database), map_digest(database)) == expected
    finally:
        target.write_bytes(original)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("baseline", type=Path, help="Baseline src directory")
    parser.add_argument("candidate", type=Path, help="Candidate src directory")
    parser.add_argument("--verify-forced", action="store_true", help="Rebuild each state in B2")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp).resolve()
        root = shutil.copytree(args.corpus, directory / "tree", symlinks=True)
        expected: list[tuple[str, str]] = []
        for arm in ("A1", "B1", "B2", "A2"):
            src = args.baseline if arm.startswith("A") else args.candidate
            if not (src / "synapse" / "__init__.py").is_file():
                parser.error(f"Missing package in {src}")
            env = dict(
                os.environ,
                PYTHONPATH=str(src.resolve()),
                SYNAPSE_DATA_DIR=str(directory / "data"),
                SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            )
            program = (
                "from pathlib import Path\n"
                "import sys\n"
                "from research.engine.incremental import measure\n"
                "measure(Path(sys.argv[1]), verify_forced=sys.argv[2] == 'yes')"
            )
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    program,
                    str(root),
                    "yes" if args.verify_forced and arm == "B2" else "no",
                ],
                env=env,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            )
            rows = [json.loads(line) for line in result.stdout.splitlines()]
            digests = [(row["graph"], row["repo_map"]) for row in rows]
            assert len(digests) == 5 and digests[0] == digests[2] == digests[4] != digests[3]
            assert not expected or digests == expected
            expected = digests
            for row in rows:
                print(json.dumps(dict(arm=arm, **row)), flush=True)


if __name__ == "__main__":
    main()
