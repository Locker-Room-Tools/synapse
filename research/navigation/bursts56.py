"""Compare fresh programs and Language Service reuse across actual idle eviction."""

import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from research.navigation.native25 import group_exists
from research.navigation.native52 import frames
from research.navigation.native53 import reference
from research.navigation.worker53 import Worker


def run(cache: Path, root: Path) -> None:
    compiler = cache / "cycle31/tools/node_modules/typescript/lib/typescript.js"
    cases = reference(root, compiler, frames()[:2])
    for trial in range(3):
        for mode in ("fresh", "invalidate"):
            with closing(Worker(root, compiler)) as worker:
                worker.mode = mode
                for burst in range(2):
                    times = []
                    for i, (sources, expected) in enumerate(cases * 2):
                        start = monotonic()
                        reply = worker.request(f"{burst}-{i}", sources)
                        times.append(round(1000 * (monotonic() - start), 1))
                        assert reply["evidence"] == expected
                    sample = worker.request("sample", {}, action="memory")
                    assert len(worker.pids) == burst + 1
                    assert worker.evicted.wait(worker.idle + 3)
                    assert not group_exists(worker.pids[-1])
                    print(
                        trial,
                        mode,
                        burst,
                        *times,
                        *(round(sample[k] / 2**20, 1) for k in ("heapUsed", "rss")),
                    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp).resolve())
