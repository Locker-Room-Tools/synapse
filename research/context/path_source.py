"""Measure path-only, opt-in excerpts and separate line windows on fixed chains."""

import argparse
import json
from collections import Counter
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Any

from research.benchmarks.chains import Chain, questions, score_path
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_path


def orient_pair(
    root: Path, index: SymbolIndex, case: Chain, count: Callable[[str], int]
) -> tuple[tuple[str, str], int]:
    case.check_source(root)
    terms = (case.start, case.end)
    raw = orient_workspace(index, OrientRequest(terms), workspace_root=root)
    orientation = count(json.dumps({"terms": terms}, separators=(",", ":"))) + count(raw)
    data = json.loads(raw)
    handles = {
        (s["n"], data["files"][s["f"]]): s["h"]
        for key in ("matches", "weak")
        for s in data.get(key, [])
        if s.get("k") == "function"
    }
    pair = (handles[case.start, case.start_file], handles[case.end, case.end_file])
    return pair, orientation


def replay(root: Path, language: str, count: Callable[[str], int]) -> Counter[str]:
    index = SymbolIndex(db_path(root))
    results: Counter[str] = Counter()

    def cost(args: dict[str, object], reply: str) -> int:
        return count(json.dumps(args, separators=(",", ":"))) + count(reply)

    def inspect(**args: Any) -> tuple[dict[str, Any], int]:
        raw = inspect_symbols(index, InspectRequest(**args), workspace_root=root)
        return json.loads(raw), cost(args, raw)

    for case in questions(language):
        pair, orientation = orient_pair(root, index, case, count)
        plain, route = inspect(symbols=pair, mode="path")
        rich, excerpts = inspect(symbols=pair, mode="path", focus="source")
        status = score_path(case, plain)
        if score_path(case, rich) != status or status == "review":
            raise ValueError(f"Unexpected route for {case}")
        results[status] += 1
        results.update(
            plain=orientation + route,
            separate=orientation + route,
            focused=orientation + excerpts,
        )
        if status != "verified":
            continue
        for caller, hop in zip(rich["nodes"][:-1], rich["hops"], strict=True):
            line = hop["line"]
            window, tokens = inspect(symbols=(caller["h"],), line=line)
            results["separate"] += tokens
            item = window["window"]
            source = rich["src"][hop["src"]]
            start, end = source["lines"]
            expected = (root / hop["file"]).read_bytes().decode().split("\n")
            if not start <= line <= end or source["text"] != "\n".join(expected[start - 1 : end]):
                raise ValueError(f"Wrong excerpt for {case}")
            if item["text"].split("\n")[line - item["lines"][0]] != expected[line - 1]:
                raise ValueError(f"Wrong separate window for {case}")
            results["sites"] += 1
    return results


def main() -> None:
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


if __name__ == "__main__":
    main()
