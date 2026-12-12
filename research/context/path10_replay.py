"""Compare structural evidence and full tool-wire cost on frozen roots."""

import argparse
import json
from collections import Counter
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Any

from research.benchmarks.chains import Chain, questions, score_batch, score_path
from research.context.path9_replay import owner_case
from research.context.path10 import supplement
from research.context.path_source import orient_pair
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_path


def local(file: str, start: str, first: int, via: str, second: int, end: str) -> Chain:
    return Chain(file, start, first, file, via, second, file, end)


ANIMATION = "browser/ui/animations/animations.ts"
SCENARIOS = {
    "py": {
        "py_maint": owner_case(),
        "py_list": local(
            "src/synapse/cli/config_codecs.py",
            "write_entry",
            103,
            "_ensure_list",
            172,
            "_ensure_mapping",
        ),
        "py_toml": local(
            "src/synapse/cli/installer.py",
            "install_mcp_server",
            115,
            "_install_toml_config",
            329,
            "_dry_run_action",
        ),
    },
    "ts": {
        "ts_fuzzy": local(
            "common/fuzzyScorer.ts",
            "doScoreItemFuzzy",
            470,
            "doScoreItemFuzzyMultiple",
            483,
            "doScoreItemFuzzySingle",
        ),
        "ts_icon": local(
            ANIMATION,
            "triggerClickAnimation",
            486,
            "triggerFloatingIconsAnimation",
            231,
            "createOverlay",
        ),
        "ts_grid": local(
            "browser/ui/grid/grid.ts",
            "createSerializedGrid",
            946,
            "createSerializedNode",
            912,
            "isGridBranchNodeDescriptor",
        ),
        "ts_rays": local(
            ANIMATION,
            "triggerClickAnimation",
            493,
            "triggerRadiantLinesAnimation",
            392,
            "createOverlay",
        ),
    },
}


def measure(
    root: Path, index: SymbolIndex, case: Chain, count: Callable[[str], int], *, source: bool
) -> Counter[str]:
    pair, orientation = orient_pair(root, index, case, count)

    def cost(args: dict[str, Any]) -> int:
        return count(json.dumps(args, separators=(",", ":")))

    def request(**args: Any) -> str:
        return inspect_symbols(index, InspectRequest(**args), workspace_root=root)

    args: dict[str, Any] = {"symbols": pair, "mode": "path"}
    if source:
        args["focus"] = "source"
    raw = request(**args)
    result = Counter(cases=1, requests=2, primary_tokens=orientation + cost(args) + count(raw))
    result["primary_hits"] = int(score_path(case, json.loads(raw)) == "verified")
    batch_args = {"symbols": pair}
    batch = request(**batch_args)
    result["batch_hits"] = int(score_batch(case, json.loads(batch)) == "verified")
    result["batch_tokens"] = orientation + cost(batch_args) + count(batch)

    def extra(**kwargs: Any) -> str:
        result["extra_inspections"] += 1
        return request(**kwargs)

    wire = supplement(raw, extra, source=source)
    reply = json.loads(wire)
    result["candidate_tokens"] = orientation + cost(args) + count(wire)
    result["candidate_hits"] = result["primary_hits"]
    if route := reply.get("alternative"):
        result["alternatives"] = 1
        result["candidate_hits"] |= int(score_path(case, route) == "verified")
        if source:
            for hop in route["hops"]:
                excerpt = route["src"][hop["src"]]
                start, end = excerpt["lines"]
                disk = (root / hop["file"]).read_bytes().decode().split("\n")
                if not start <= hop["line"] <= end or excerpt["text"] != "\n".join(
                    disk[start - 1 : end]
                ):
                    raise ValueError(f"Bad excerpt for {case}")
    elif raw != wire:
        raise ValueError("Primary changed without an alternative")
    return result


def replay(root: Path, language: str, count: Callable[[str], int]) -> dict[str, Any]:
    index = SymbolIndex(db_path(root))
    results: dict[str, Any] = {}
    for source in (False, True):
        fixed: Counter[str] = Counter()
        for case in questions(language):
            fixed.update(measure(root, index, case, count, source=source))
        scenarios = {
            key: measure(root, index, case, count, source=source)
            for key, case in SCENARIOS[language].items()
        }
        results["source" if source else "plain"] = {"fixed": fixed, "scenarios": scenarios}
    return results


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
            ),
            sort_keys=True,
        )
    )
