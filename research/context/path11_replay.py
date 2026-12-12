"""Replay known intermediates and fingerprint ordinary path replies on frozen roots."""

import argparse
import hashlib
import json
from collections import Counter
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Any

from research.benchmarks.chains import Chain, questions, score_path
from research.context.path10_replay import SCENARIOS
from research.context.path_source import orient_pair
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_path


def selectors(
    root: Path, index: SymbolIndex, case: Chain, count: Callable[[str], int]
) -> tuple[tuple[str, ...], int]:
    terms = (case.start, case.via, case.end)
    raw = orient_workspace(index, OrientRequest(terms), workspace_root=root)
    data = json.loads(raw)
    handles = {
        (s["n"], data["files"][s["f"]]): s["h"]
        for key in ("matches", "weak")
        for s in data.get(key, [])
        if s.get("k") == "function"
    }
    files = (case.start_file, case.via_file, case.end_file)
    keys = tuple(handles[key] for key in zip(terms, files, strict=True))
    return keys, count(json.dumps({"terms": terms}, separators=(",", ":"))) + count(raw)


def check_source(root: Path, reply: dict[str, Any]) -> None:
    for hop in reply.get("hops", []):
        excerpt = reply["src"][hop["src"]]
        start, end = excerpt["lines"]
        disk = (root / hop["file"]).read_bytes().decode().split("\n")
        if not start <= hop["line"] <= end or excerpt["text"] != "\n".join(disk[start - 1 : end]):
            raise ValueError(f"Bad excerpt for {hop}")


def replay(
    root: Path, language: str, count: Callable[[str], int], *, pairs_only: bool
) -> dict[str, Any]:
    index = SymbolIndex(db_path(root))
    results: dict[str, Any] = {}
    digest = hashlib.sha256()
    groups = {"fixed": questions(language), "branch": list(SCENARIOS[language].values())}
    for focus in ("default", "source"):

        def request(keys: tuple[str, ...], focus: str = focus) -> tuple[str, int]:
            args: dict[str, Any] = {"symbols": keys, "mode": "path"}
            if focus == "source":
                args["focus"] = focus
            raw = inspect_symbols(index, InspectRequest(**args), workspace_root=root)
            if focus == "source":
                check_source(root, json.loads(raw))
            return raw, count(json.dumps(args, separators=(",", ":"))) + count(raw)

        for group, cases in groups.items():
            totals: Counter[str] = Counter()
            for case in cases:
                pair, cost = orient_pair(root, index, case, count)
                raw, tokens = request(pair)
                digest.update(raw.encode())
                totals["pair_tokens"] += cost + tokens
                totals["pair_hits"] += score_path(case, json.loads(raw)) == "verified"
                if pairs_only:
                    continue
                keys, cost = selectors(root, index, case, count)
                first, a = request(keys[:2])
                second, b = request(keys[1:])
                left, right = json.loads(first), json.loads(second)
                split: dict[str, Any] = {"status": "not-found"}
                if left["status"] == right["status"] == "found":
                    split.update(
                        status="found",
                        nodes=left["nodes"] + right["nodes"][1:],
                        hops=left["hops"] + right["hops"],
                    )
                combined, c = request(keys)
                totals["split_tokens"] += cost + a + b
                totals["split_hits"] += score_path(case, split) == "verified"
                totals["via_tokens"] += cost + c
                totals["via_hits"] += score_path(case, json.loads(combined)) == "verified"
            results[f"{group}_{focus}"] = totals
    results["pair_sha256"] = digest.hexdigest()
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=("py", "ts"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--pairs-only", action="store_true")
    args = parser.parse_args()
    codec = import_module("tiktoken").get_encoding("o200k_base")
    print(
        json.dumps(
            replay(
                args.root.resolve(strict=True),
                args.language,
                lambda s: len(codec.encode_ordinary(s)),
                pairs_only=args.pairs_only,
            ),
            sort_keys=True,
        )
    )
