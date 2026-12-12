"""Compare forced builds of local snapshots, checking graph, map and FTS equality."""

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from statistics import median
from typing import Any

REPO = Path(__file__).resolve().parents[2]
ORDER = (("base", "candidate"), ("candidate", "base"), ("candidate", "base"), ("base", "candidate"))


def build(src: Path, root: Path) -> dict[str, Any]:
    """Run the same harness in a new interpreter for each source tree."""
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONPATH=os.pathsep.join((str(src), str(REPO))))
    output = subprocess.check_output(
        [sys.executable, "-m", "research.engine.cold10", str(root)], env=env, cwd=REPO
    )
    row: dict[str, Any] = json.loads(output)
    if Path(row["source"]) != src:
        raise ValueError(f"Expected {src}, imported {row['source']}")
    return row


def compare(
    base: Path, candidate: Path, roots: Sequence[Path], *, cross_version: bool = False
) -> Iterator[dict[str, Any]]:
    sources = {"base": base.resolve(strict=True), "candidate": candidate.resolve(strict=True)}
    paths = [root.resolve(strict=True) for root in roots]
    if sources["base"] == sources["candidate"] or not paths or len(set(paths)) != len(paths):
        raise ValueError("Supply two different src directories and distinct project roots")
    inputs: dict[Path, dict[str, Any]] = {}
    outputs: dict[tuple[Path, str], dict[str, Any]] = {}
    totals: dict[str, list[float]] = {arm: [] for arm in sources}
    elapsed: dict[str, list[float]] = {arm: [] for arm in sources}
    for number, order in enumerate(ORDER, 1):
        for arm in sources:
            totals[arm].append(0.0)
            elapsed[arm].append(0.0)
        for root in paths:
            for arm in order:
                row = build(sources[arm], root)
                source = inputs.setdefault(root, row)
                output = outputs.setdefault((root, arm), row) if cross_version else source
                for key in ("files", "inputs", "graph", "repo_map", "search"):
                    expected = source if key in ("files", "inputs") else output
                    if expected[key] != row[key]:
                        raise ValueError(f"{root} pair {number} {arm} differs in {key}")
                totals[arm][-1] += row["cpu"]
                elapsed[arm][-1] += row["wall"]
                yield dict(pair=number, arm=arm, root=str(root), **row)
    yield {
        "files": sum(row["files"] for row in inputs.values()),
        "median_cpu_s": {arm: median(values) for arm, values in totals.items()},
        "median_wall_s": {arm: median(values) for arm, values in elapsed.items()},
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("base", type=Path, help="Baseline src directory")
    cli.add_argument("candidate", type=Path, help="Candidate src directory")
    cli.add_argument("roots", type=Path, nargs="+")
    cli.add_argument(
        "--cross-version",
        action="store_true",
        help="Allow output changes between versions while checking repeatability within each",
    )
    args = cli.parse_args()
    for result in compare(args.base, args.candidate, args.roots, cross_version=args.cross_version):
        print(json.dumps(result), flush=True)
