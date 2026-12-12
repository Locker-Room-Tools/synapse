"""Compare daemon polling to full reconciliation in a disposable local cache."""

import os
import shutil
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import process_time
from unittest.mock import patch

from research.engine.worktree_seed import verify
from synapse.core.indexing import index_workspace, iter_source_files
from synapse.core.provenance import installation_changed
from synapse.core.watch.reconcile import PollingSweep, reconcile_workspace


def compare(source: Path, tmp: Path) -> None:
    root = tmp / "workspace"
    root.mkdir()
    for path in iter_source_files(source):
        destination = root / path.relative_to(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
    index_workspace(root, force=True)
    reference = verify(root)
    warm = PollingSweep(600)
    samples: dict[str, list[float]] = {"baseline": [], "warm": [], "fresh": []}
    modes = list(samples)
    for i in range(13):
        for mode in modes:
            start = process_time()
            if mode == "baseline":
                reconcile_workspace(root)
            else:
                assert not installation_changed()
                sweep = warm if mode == "warm" else PollingSweep(600)
                sweep.poll(root)
            elapsed = (process_time() - start) * 1000
            if i:
                samples[mode].append(elapsed)
        modes.append(modes.pop(0))
    assert verify(root) == reference
    print(source.name, len(list(iter_source_files(root))), reference["inputs"])
    print({name: round(median(values), 2) for name, values in samples.items()}, flush=True)


if __name__ == "__main__":
    if not __debug__ or not sys.argv[1:]:
        raise SystemExit("Run with assertions enabled and at least one source snapshot.")
    for argument in sys.argv[1:]:
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, SYNAPSE_DATA_DIR=str(Path(directory) / "store")),
        ):
            compare(Path(argument).resolve(strict=True), Path(directory))
