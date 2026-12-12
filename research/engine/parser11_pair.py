"""Interleave two local versions of parser.py on identical in-memory inputs."""

import argparse
import importlib.util
import json
import os
import sys
from collections import Counter
from pathlib import Path
from time import process_time_ns
from types import ModuleType

from synapse.core.indexing import iter_source_files, parser
from synapse.core.languages import detect_language


def baseline(path: Path) -> ModuleType:
    """Load a trusted checkout's parser against the same grammar and binding code."""
    name = "synapse.core.indexing.baseline_parser"
    spec = importlib.util.spec_from_file_location(name, path)
    if not spec or not spec.loader:
        raise ValueError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def measure(root: Path, previous: ModuleType) -> None:
    costs: Counter[str] = Counter()
    count = 0
    warmed: set[str] = set()
    for path in iter_source_files(root):
        language = detect_language(path)
        assert language
        source = path.read_bytes()
        if language not in warmed:
            previous.parse_source(path, language, source, root)
            parser.parse_source(path, language, source, root)
            warmed.add(language)
        # Each implementation goes first and last on alternate files.
        arms = [("base", previous), ("current", parser)]
        if count % 2:
            arms.reverse()
        for label, module in arms + arms[::-1]:
            start = process_time_ns()
            module.parse_source(path, language, source, root)
            costs[label] += process_time_ns() - start
        count += 1
    print(json.dumps({"files": count, "cpu_s": {k: v / 2e9 for k, v in costs.items()}}))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("baseline", type=Path, help="Trusted local parser.py")
    args = cli.parse_args()
    os.environ["SYNAPSE_NO_IGNORE_BOOTSTRAP"] = "1"
    measure(args.root.resolve(strict=True), baseline(args.baseline.resolve(strict=True)))
