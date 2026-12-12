"""Measure selective caller source and the cost of reopening omitted sites."""

import argparse
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from typing import Any

from research.benchmarks.chains import Chain, questions, score_path
from research.context.path9 import project
from research.context.path_source import orient_pair
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_path

# Caller ranges cited by TRIAL8_KEY, including invocation lines. Never used for selection.
RANGES = {
    "synapse_add_ignored_directories": ([(555, 555)], [(567, 567), (569, 588)]),
    "has_managed_instruction_block": ([(57, 60)], [(47, 52)]),
    "ensure_watch_daemon": ([(155, 155)], [(126, 141)]),
    "rename": ([(498, 518)], [(48, 59)]),
    "top": ([(304, 309)], [(350, 355)]),
    "isMediaSourceAllowed": ([(673, 683), (688, 693)], [(665, 666)]),
}


def owner_case() -> Chain:
    daemon = "src/synapse/core/watch/daemon.py"
    return Chain(
        daemon,
        "ensure_watch_daemon",
        155,
        daemon,
        "_install_missing_relation_index",
        137,
        "src/synapse/core/watch/supervisor.py",
        "request_watch_stop",
    )


def measure(
    root: Path, index: SymbolIndex, case: Chain, count: Callable[[str], int]
) -> Counter[str]:
    pair, orientation = orient_pair(root, index, case, count)
    request = InspectRequest(pair, mode="path", focus="source")
    raw = inspect_symbols(index, request, workspace_root=root)
    args = {"symbols": pair, "mode": "path", "focus": "source"}
    overhead = orientation + count(json.dumps(args, separators=(",", ":")))
    control = json.loads(raw)
    status = score_path(case, control)
    if status == "review":
        alternate = replace(owner_case(), first=169, via="_stop_incompatible_writer", second=107)
        if case != owner_case() or score_path(alternate, control) != "verified":
            raise ValueError(f"Unexpected route for {case}")
        status = "alternate"
    elif status not in {"verified", "not-found"}:
        raise ValueError(f"Unexpected {status} for {case}")
    result = Counter({status: 1})
    want: set[tuple[str, int]] = set()
    if case.start in RANGES:
        for path, spans in zip((case.start_file, case.via_file), RANGES[case.start], strict=True):
            for start, end in spans:
                want.update((path, line) for line in range(start, end + 1))
        result["labeled"] = len(want)

    for arm, wire in (
        ("all", raw),
        ("first", project(raw, "first")),
        ("last", project(raw, "last")),
    ):
        data = json.loads(wire)
        cost = overhead + count(wire)
        result[arm] = cost
        if status == "not-found":
            if wire != raw:
                raise ValueError("Miss changed")
            continue
        if score_path(alternate if status == "alternate" else case, data) != "verified":
            raise ValueError("Route changed")
        seen: set[tuple[str, int]] = set()
        missing = 0
        for caller, hop in zip(data["nodes"][:-1], data["hops"], strict=True):
            path, line = hop["file"], hop["line"]
            disk = (root / path).read_bytes().decode().split("\n")
            if "src" in hop:
                src = data["src"][hop["src"]]
                start, end = src["lines"]
                if not start <= line <= end or src["text"] != "\n".join(disk[start - 1 : end]):
                    raise ValueError(f"Wrong excerpt for {case}")
                seen.update((path, n) for n in range(start, end + 1))
            else:
                missing += 1
                symbols = (caller["h"],)
                lookup = inspect_symbols(
                    index, InspectRequest(symbols, line=line), workspace_root=root
                )
                window = json.loads(lookup)["window"]
                if window["text"].split("\n")[line - window["lines"][0]] != disk[line - 1]:
                    raise ValueError(f"Wrong recovery for {case}")
                params = json.dumps({"symbols": symbols, "line": line}, separators=(",", ":"))
                result[arm + "_extra"] += count(params) + count(lookup)
        if missing != int(arm != "all") or data["coverage"]["source_omitted"] != missing:
            raise ValueError(f"Unexpected omission count for {case}")
        result[arm + "_lines"] = len(seen)
        result[arm + "_hits"] = len(seen & want)
    return result


def replay(root: Path, language: str, count: Callable[[str], int]) -> dict[str, Any]:
    index = SymbolIndex(db_path(root))
    fixed: Counter[str] = Counter()
    scenarios: dict[str, Counter[str]] = {}
    for case in questions(language):
        result = measure(root, index, case, count)
        fixed.update(result)
        if case.start in RANGES:
            scenarios[case.start] = result
    if language == "py":
        case = owner_case()
        scenarios[case.start] = measure(root, index, case, count)
    if len(scenarios) != 3:
        raise ValueError(f"Missing cycle 8 scenario for {language}")
    return {"fixed": fixed, "scenarios": scenarios}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=("py", "ts"))
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    codec = import_module("tiktoken").get_encoding("o200k_base")
    print(
        json.dumps(
            replay(
                args.root.resolve(strict=True),
                args.language,
                lambda s: len(codec.encode_ordinary(s)),
            )
        )
    )
