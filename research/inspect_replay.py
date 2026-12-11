"""Measure caller coverage and JSON token cost on an already indexed Synapse checkout."""

import argparse
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from importlib import import_module
from pathlib import Path
from statistics import median
from typing import Any

from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_path

_FIELDS = ["f", "l", "res", "conf", "use"]
_GROUPS = ("callers", "callees", "refs_in", "refs_out")


def expand_groups(raw: str) -> dict[str, Any]:
    """Recover the previous endpoint dictionaries and verify lossless reconstruction."""
    payload: dict[str, Any] = json.loads(raw)
    fields = payload.pop("group_fields", None)
    if fields is None:
        return payload
    for symbol in payload.get("symbols", []):
        for key in _GROUPS:
            groups = symbol.get(key, [])
            for i, row in enumerate(groups):
                keys = fields[:-1] if len(row) == len(fields) - 1 else fields
                group = {k: v for k, v in zip(keys, row, strict=True) if v is not None}
                if [group.get(k) for k in fields if k != "more" or group.get(k)] != row:
                    raise ValueError("Group expansion changed evidence")
                groups[i] = group
    return payload


def _site_lists(payload: dict[str, Any]) -> Iterator[list[Any]]:
    for symbol in payload.get("symbols", []):
        for key in _GROUPS:
            for group in symbol.get(key, []):
                yield group.get("sites", [])
        yield symbol.get("hypotheses", [])


def compact_sites(raw: str) -> str:
    """Pack sites while keeping the original endpoint objects."""
    payload = json.loads(raw)
    if "site_fields" in payload:
        return raw
    batches = list(_site_lists(payload))
    sites = [site for batch in batches for site in batch]
    if not sites or any(not {"f", "conf"} <= site.keys() <= set(_FIELDS) for site in sites):
        return raw
    payload["site_fields"] = _FIELDS
    for batch in batches:
        batch[:] = [[site.get(key) for key in _FIELDS] for site in batch]
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def expand_sites(raw: str) -> dict[str, Any]:
    """Recover historical dictionaries, omitting unavailable optional fields."""
    payload = expand_groups(raw)
    fields = payload.pop("site_fields", None)
    if fields:
        for batch in _site_lists(payload):
            batch[:] = [
                {key: value for key, value in zip(fields, row, strict=True) if value is not None}
                for row in batch
            ]
    return payload


def mixed_targets(database: Path) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as conn:
        return conn.execute("""
            SELECT s.handle, s.name
            FROM symbols s JOIN relations r ON r.to_symbol_id = s.id
            JOIN symbols x ON r.from_symbol_id = x.id
            WHERE s.file_path LIKE 'src/%' AND r.usage_kind = 'invocation'
            GROUP BY s.id
            HAVING max(x.file_path LIKE 'src/%') AND max(x.file_path LIKE 'tests/%')
            ORDER BY s.file_path, s.start_line, s.id
        """).fetchall()


def _caller_paths(symbol: dict[str, Any], files: list[str]) -> tuple[bool, bool]:
    paths = [files[g["f"]] for g in symbol.get("callers", []) if "f" in g]
    return any(p.startswith("src/") for p in paths), any(p.startswith("tests/") for p in paths)


def measure(responses: list[str], count: Callable[[str], int]) -> dict[str, int | float]:
    tokens = []
    packed = []
    expanded = []
    relation_sites = hypotheses = groups = 0
    estimates = []
    source_lines = src = tests = both = returned = 0
    for raw in responses:
        payload = expand_groups(raw)
        if "site_fields" in payload:
            original = json.dumps(expand_sites(raw), separators=(",", ":"), ensure_ascii=False)
            compact = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
            if json.loads(compact_sites(original)) != payload:
                raise ValueError("Site expansion changed evidence")
        else:
            original = raw
            compact = compact_sites(raw)
            if expand_sites(compact) != payload:
                raise ValueError("Site packing changed evidence")
        expanded.append(count(original))
        relation_sites += payload.get("coverage", {}).get("relations_returned", 0)
        tokens.append(count(raw))
        packed.append(count(compact))
        estimates.append(payload["budget"]["estimated_tokens"])
        for symbol in payload.get("symbols", []):
            production, test = _caller_paths(symbol, payload["files"])
            src += production
            tests += test
            both += production and test
            returned += 1
            hypotheses += len(symbol.get("hypotheses", []))
            groups += sum(len(symbol.get(key, [])) for key in _GROUPS)
            source_lines += len(symbol.get("src", {}).get("text", "").splitlines())
    return {
        "requests": len(responses),
        "symbols_returned": returned,
        "with_src": src,
        "with_tests": tests,
        "with_both": both,
        "source_lines": source_lines,
        "median_estimate": median(estimates),
        "median_tokens": median(tokens),
        "tokens": sum(tokens),
        "packed_tokens": sum(packed),
        "expanded_tokens": sum(expanded),
        "relation_groups": groups,
        "relation_sites": relation_sites,
        "hypotheses": hypotheses,
        "above_2400": sum(n > 2400 for n in tokens),
    }


def replay(root: Path, count: Callable[[str], int]) -> dict[str, Any]:
    database = db_path(root)
    targets = mixed_targets(database)
    if not targets:
        raise ValueError("Expected indexed src/ declarations called from both src/ and tests/")
    index = SymbolIndex(database)
    result: dict[str, Any] = {"targets": len(targets)}
    for size in (1, 3):
        responses = []
        complete = oriented = 0
        for start in range(0, len(targets) - size + 1, size):
            batch = targets[start : start + size]
            handles = tuple(h for h, _ in batch)
            names = tuple(name for _, name in batch)
            first = orient_workspace(index, OrientRequest(terms=names), workspace_root=root)
            primary = {m["h"] for m in json.loads(first).get("matches", [])}
            raw = inspect_symbols(index, InspectRequest(symbols=handles), workspace_root=root)
            responses.append(raw)
            if not primary.issuperset(handles):
                continue
            oriented += 1
            payload = expand_groups(raw)
            symbols = payload.get("symbols", [])
            if {s["h"] for s in symbols} == set(handles) and all(
                all(_caller_paths(s, payload["files"])) for s in symbols
            ):
                complete += 1
        if responses:
            result[str(size)] = dict(
                measure(responses, count), all_primary=oriented, two_call_complete=complete
            )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    encoding = import_module("tiktoken").get_encoding("o200k_base")
    print(
        json.dumps(
            replay(args.workspace.resolve(), lambda s: len(encoding.encode_ordinary(s))), indent=2
        )
    )
