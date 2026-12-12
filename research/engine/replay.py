"""Measure warm inspection on a pinned, already indexed Synapse checkout."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from unittest.mock import patch

from research.inspect_replay import mixed_targets
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, budget, inspect_symbols
from synapse.core.workspace import db_path


def requests(database: Path) -> list[tuple[str, InspectRequest]]:
    handles = [handle for handle, _ in mixed_targets(database)]
    if not handles:
        raise ValueError("Expected indexed src/ declarations called from src/ and tests/")
    cases = [
        (f"{size}:{start}", InspectRequest(symbols=tuple(handles[start : start + size])))
        for size in (1, 3)
        for start in range(0, len(handles) - size + 1, size)
    ]
    cases.append(
        (
            "wide:min-budget",
            InspectRequest(
                symbols=tuple(handles[:8]), token_budget=budget.INSPECT_MIN_TOKEN_BUDGET
            ),
        )
    )
    return cases


def replay(root: Path, database: Path, iterations: int) -> list[dict[str, object]]:
    cases = requests(database)
    index = SymbolIndex(database)
    results: list[dict[str, object]] = []
    serialize = budget.serialize
    calls = serialized_bytes = 0

    def counted_serialize(payload: dict[str, object]) -> str:
        nonlocal calls, serialized_bytes
        text = serialize(payload)
        calls += 1
        serialized_bytes += len(text.encode("utf-8"))
        return text

    with patch.object(budget, "serialize", counted_serialize):
        for label, request in cases:
            calls = serialized_bytes = 0
            raw = inspect_symbols(index, request, workspace_root=root).encode("utf-8")
            results.append(
                {
                    "case": label,
                    "symbols": request.symbols,
                    "token_budget": request.token_budget,
                    "sha256": sha256(raw).hexdigest(),
                    "wire_bytes": len(raw),
                    "serialize_calls": calls,
                    "serialized_bytes": serialized_bytes,
                }
            )

    wall_ns: list[list[int]] = [[] for _ in cases]
    cpu_ns: list[list[int]] = [[] for _ in cases]
    for _ in range(iterations):
        for position, (_, request) in enumerate(cases):
            wall_start = perf_counter_ns()
            cpu_start = process_time_ns()
            inspect_symbols(index, request, workspace_root=root)
            cpu_ns[position].append(process_time_ns() - cpu_start)
            wall_ns[position].append(perf_counter_ns() - wall_start)

    for result, wall_samples, cpu_samples in zip(results, wall_ns, cpu_ns, strict=True):
        result["wall_ns"] = wall_samples
        result["cpu_ns"] = cpu_samples
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("database", type=Path, nargs="?")
    parser.add_argument("--iterations", type=int, default=5)
    args = parser.parse_args()
    if args.iterations < 1:
        parser.error("--iterations must be positive")
    root = args.workspace.resolve()
    database = args.database.resolve() if args.database else db_path(root)
    print(json.dumps(replay(root, database, args.iterations), separators=(",", ":")))


if __name__ == "__main__":
    main()
