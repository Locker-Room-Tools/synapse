"""Measure one revision on an isolated copy of a pinned source tree."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import shutil
import sqlite3
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from time import perf_counter, process_time
from typing import Any
from unittest.mock import patch

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace, pipeline, references
from synapse.core.watch import worker
from synapse.core.workspace import db_path


@contextmanager
def phases(enabled: bool) -> Iterator[Counter[str]]:
    cpu: Counter[str] = Counter()

    def timed(key: str, fn: Callable[..., Any]) -> Callable[..., Any]:
        def measured(*args: Any, **kwargs: Any) -> Any:
            start = process_time()
            result = fn(*args, **kwargs)
            cpu[key] += round((process_time() - start) * 1_000_000)
            return result

        return measured

    with ExitStack() as stack:
        if enabled:
            for module in (pipeline, worker, references, SymbolIndex):
                for name in (
                    "replace_symbols_for_file",
                    "add_relations_for_file",
                    "parse_source",
                    "reconcile_affected_references",
                    "refresh_repo_map",
                    "create_secondary_indexes",
                    "build_reference_relations",
                    "symbol_name_index",
                    "symbol_resolution_facts",
                    "build_resolution_facts",
                    "reference_source_files",
                ):
                    if hasattr(module, name):
                        stack.enter_context(
                            patch.object(
                                module,
                                name,
                                timed(
                                    f"{module.__name__.split('.')[-1]}.{name}",
                                    getattr(module, name),
                                ),
                            )
                        )
        yield cpu


def graph(database: Path) -> str:
    digest = hashlib.sha256()
    with closing(sqlite3.connect(database)) as conn:
        for table in ("symbols", "relations"):
            for row in conn.execute(f"SELECT * FROM {table} ORDER BY id"):
                digest.update(repr(row).encode())
    return digest.hexdigest()


def probe(root: Path, edit: Path) -> bytes:
    target = root / edit
    if edit.is_absolute() or target.resolve() != target or not target.is_file():
        raise ValueError("Select a regular file inside the copy")
    return {
        ".py": b"\n\ndef cycle_probe() -> None:\n    cycle_probe()\n",
        ".ts": b"\nfunction cycle_probe(): void { cycle_probe(); }\n",
    }[edit.suffix]


def measure(root: Path, edit: Path, profile: bool, forced_only: bool) -> None:
    target = root / edit
    addition = probe(root, edit)
    original = target.read_bytes()
    initial_graph = ""
    initial_symbols = 0
    for step in ("forced", "unchanged", "edit", "watch_revert"):
        if step == "edit":
            target.write_bytes(original + addition)
        if step == "watch_revert":
            target.write_bytes(original)
        with phases(profile) as costs:
            start, cpu = perf_counter(), process_time()
            if step == "watch_revert":
                stats = worker.WatchWorker(root).apply_batch(
                    reindex_paths=[edit.as_posix()], remove_paths=[]
                )
                assert stats.indexed_files == 1 and not stats.failed_files
            else:
                result = index_workspace(root, force=step == "forced")
                assert not result.failed_files and result.total_files
                expected = {"forced": result.total_files, "edit": 1, "unchanged": 0}
                assert result.indexed_files == expected[step], result
            wall, elapsed = perf_counter() - start, process_time() - cpu
        db = db_path(root)
        if step == "forced":
            initial_symbols = result.total_symbols
        row = dict(
            step=step,
            wall=wall,
            cpu=elapsed,
            phases_us=costs,
            rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            db_bytes=db.stat().st_size,
            files=result.total_files,
            symbols=initial_symbols if step == "watch_revert" else result.total_symbols,
        )
        if step != "unchanged":
            current = graph(db)
            row["graph"] = current
            if step == "forced":
                initial_graph = current
            else:
                assert (step == "watch_revert") == (current == initial_graph), step
        print(json.dumps(row), flush=True)
        if forced_only:
            break


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("edit", type=Path)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument(
        "--forced-only", action="store_true", help="Stop after the initial graph digest"
    )
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    print(pipeline.__file__, file=sys.stderr)
    with tempfile.TemporaryDirectory() as temp:
        os.environ["SYNAPSE_DATA_DIR"] = str(Path(temp) / "data")
        os.environ["SYNAPSE_NO_IGNORE_BOOTSTRAP"] = "1"
        root = shutil.copytree(args.corpus, Path(temp) / "tree", symlinks=True).resolve()
        measure(root, args.edit, args.profile, args.forced_only)


if __name__ == "__main__":
    main()
