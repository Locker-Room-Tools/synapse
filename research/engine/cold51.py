"""Measure one empty-index build per interpreter, optionally with CPU profiling."""

import argparse
import cProfile
import json
import os
import pstats
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from research.engine.rc50 import sources
from synapse.core.index import INDEX_WRITER_CONTRACT_VERSION
from synapse.core.indexing import index_workspace


def run(root: Path, profile: bool) -> dict[str, Any]:
    tracer = cProfile.Profile(timer=time.process_time) if profile else None
    wall = time.perf_counter()
    cpu = time.process_time()
    if tracer:
        tracer.enable()
    stats = index_workspace(root, force=True)
    if tracer:
        tracer.disable()
    elapsed = time.process_time() - cpu
    duration = time.perf_counter() - wall
    assert not stats.failed_files
    result: dict[str, Any] = dict(
        writer=INDEX_WRITER_CONTRACT_VERSION,
        files=stats.total_files,
        symbols=stats.total_symbols,
        wall=duration * 1000,
        cpu=elapsed * 1000,
    )
    if tracer:
        entries = pstats.Stats(tracer).get_stats_profile().func_profiles
        result["profile"] = {
            name: [item.ncalls, item.tottime, item.cumtime]
            for name, item in entries.items()
            if item.cumtime >= 0.003
        }
    return result


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", choices=("cobra", "cJSON", "Dapper"))
    cli.add_argument("archives", type=Path)
    cli.add_argument("--profile", action="store_true")
    args = cli.parse_args()
    with TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        os.environ.update(SYNAPSE_DATA_DIR=str(base / "data"), SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        workspace = base / "workspace"
        workspace.mkdir()
        sources(args.project, workspace, args.archives, base)
        print(json.dumps(dict(project=args.project, **run(workspace, args.profile))))


if __name__ == "__main__":
    main()
