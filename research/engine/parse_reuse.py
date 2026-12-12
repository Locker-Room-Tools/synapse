"""Compare sequential builds, bounded cross-root reuse and process prefetch."""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import resource
import shutil
import tempfile
from collections.abc import Iterator
from concurrent.futures import Future, ProcessPoolExecutor
from contextlib import contextmanager, nullcontext
from functools import lru_cache
from itertools import batched
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

from research.engine.cycle5 import graph, probe
from synapse.core.indexing import (
    ParsedSource,
    index_workspace,
    iter_source_files,
    parse_source,
    pipeline,
)
from synapse.core.languages import detect_language
from synapse.core.workspace import db_path


@lru_cache(maxsize=1024)
def cached(relative: Path, language: str, data: bytes) -> ParsedSource:
    # Only for one process with fixed queries, grammars and parser code.
    return parse_source(relative, language, data, workspace_root=Path("."))


def reuse(path: Path, language: str, source_bytes: bytes, workspace_root: Path) -> ParsedSource:
    return cached(path.relative_to(workspace_root), language, source_bytes)


@contextmanager
def prefetch() -> Iterator[None]:
    pending: dict[Path, tuple[bytes, Future[ParsedSource]]] = {}

    def files(root: Path) -> Iterator[Path]:
        for batch in batched(iter_source_files(root), 32):
            for path in batch:
                language = detect_language(path)
                assert language is not None
                data = path.read_bytes()
                pending[path] = (data, pool.submit(parse_source, path, language, data, root))
            yield from batch
            assert not pending

    def consume(
        path: Path, language: str, source_bytes: bytes, workspace_root: Path
    ) -> ParsedSource:
        data, future = pending.pop(path)
        assert data == source_bytes
        return future.result()

    with (
        ProcessPoolExecutor(max_workers=3, mp_context=multiprocessing.get_context("spawn")) as pool,
        patch.object(pipeline, "iter_source_files", files),
        patch.object(pipeline, "parse_source", consume),
    ):
        yield


def build(root: Path, arm: str) -> None:
    start, cpu = perf_counter(), process_time()
    with prefetch() if arm == "pool" else nullcontext():
        stats = index_workspace(root, force=True)
    wall, elapsed = perf_counter() - start, process_time() - cpu
    assert stats.indexed_files and not stats.failed_files
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(
        json.dumps(
            dict(
                arm=arm,
                wall=wall,
                cpu=elapsed,
                child_cpu=children.ru_utime + children.ru_stime,
                rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                largest_child_rss=children.ru_maxrss,
                hits=cached.cache_info().hits,
                misses=cached.cache_info().misses,
                graph=graph(db_path(root)),
            )
        ),
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("arm", choices=("plain", "cache", "pool"))
    parser.add_argument("edit", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    with tempfile.TemporaryDirectory() as temp:
        os.environ["SYNAPSE_DATA_DIR"] = str(Path(temp) / "data")
        os.environ["SYNAPSE_NO_IGNORE_BOOTSTRAP"] = "1"
        first, second = (
            shutil.copytree(args.corpus, Path(temp) / name, symlinks=True).resolve()
            for name in ("first", "second")
        )
        target = second / args.edit
        addition = probe(second, args.edit)
        target.write_bytes(target.read_bytes() + addition)
        with (
            patch.object(pipeline, "parse_source", reuse) if args.arm == "cache" else nullcontext()
        ):
            build(first, args.arm)
            if args.arm != "pool":
                build(second, args.arm)


if __name__ == "__main__":
    main()
