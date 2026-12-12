"""Replay Python invocation sites against CPython AST call spans and charge retries."""

import argparse
import ast
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from importlib import import_module
from pathlib import Path

from research.context.cost import wire
from research.context.trajectories import snapshot
from research.navigation.snippets import SITES, Site, call_key
from synapse.core.index import hash_source
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_path


def expected_calls(path: Path, content_hash: str) -> dict[tuple[int, int, str], str]:
    data = path.read_bytes()
    if hash_source(data) != content_hash:
        raise ValueError(f"Stale index for {path}")
    lines = data.splitlines(keepends=True)
    calls = {}
    for node in ast.walk(ast.parse(data)):
        if not isinstance(node, ast.Call) or (key := call_key(node)) is None:
            continue
        if key in calls or node.end_lineno is None or node.end_col_offset is None:
            raise ValueError(f"Ambiguous AST span {path} {key}")
        segment = lines[node.lineno - 1 : node.end_lineno]
        segment[-1] = segment[-1][: node.end_col_offset]
        segment[0] = segment[0][node.col_offset :]
        calls[key] = b"".join(segment).decode()
    return calls


def replay(root: Path, count: Callable[[str], int]) -> dict[str, int]:
    totals: Counter[str] = Counter()
    with snapshot(db_path(root)) as index:
        current_file = ""
        expected: dict[tuple[int, int, str], str] = {}
        for row in index.reads.connection.execute(SITES):
            site = Site(*row)
            if site.file != current_file:
                current_file = site.file
                expected = expected_calls(root / site.file, site.original_hash)
            key = site.line, site.column, site.name.rsplit(".", 1)[-1]
            request = InspectRequest((site.caller,), mode="snippet", line=site.line)
            args = {"symbols": request.symbols, "mode": request.mode, "line": request.line}
            line = inspect_symbols(index, request, workspace_root=root)
            direct = inspect_symbols(
                index, replace(request, column=site.column), workspace_root=root
            )
            a, b = json.loads(line), json.loads(direct)
            for response in (line, direct):
                if len(response) > 4 * json.loads(response)["budget"]["budget_tokens"]:
                    raise ValueError(f"Oversized response for {site}")
            before, after = a.get("snippet"), b.get("snippet")
            correct = (
                after is not None
                and after["h"] == site.caller
                and after["file"] == site.file
                and after["line"] == site.line
                and after["column"] == site.column
                and after["call"]["text"] == expected[key]
            )
            direct_tokens = count(wire({**args, "column": site.column})) + count(direct)
            line_tokens = count(wire(args)) + count(line)
            totals["sites"] += 1
            totals["direct_tokens"] += direct_tokens
            totals["line_then_retry_tokens"] += line_tokens
            totals["ast_matches"] += correct
            if before is not None:
                totals["line_accepted"] += 1
                totals["regressions"] += not correct or {**before, "column": site.column} != after
                continue
            totals[a["snippet_rejected"]] += 1
            totals["recovered"] += correct
            totals["selector_offered"] += site.column in a.get("columns", [])
            totals["selectors_omitted"] += a.get("columns_omitted", 0)
            totals["line_then_retry_tokens"] += direct_tokens
    return dict(totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    encoding = import_module("tiktoken").get_encoding("o200k_base")
    root = parser.parse_args().root.resolve()
    print(json.dumps(replay(root, lambda text: len(encoding.encode_ordinary(text))), indent=2))
