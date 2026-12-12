"""Audit a frozen single-language tree after indexing it with the selected build."""

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from importlib import import_module
from pathlib import Path
from typing import Any

from tree_sitter import Parser, Query, QueryCursor

from research.engine.cycle5 import graph
from synapse.core.index import SymbolIndex
from synapse.core.languages import LANGUAGES, get_installed_language
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_path

# Independent syntax counts. Go call expressions include conversions.
_PATTERNS = {
    "go": """(call_expression) @calls
             (call_expression function: (index_expression)) @indexed
             (method_declaration) @methods
             (method_elem) @interface_methods""",
    "rust": """(call_expression) @calls
               (call_expression function: (generic_function)) @generic
               (function_signature_item) @signatures
               (trait_item body: (declaration_list (function_item) @defaults))""",
    "c": """(call_expression) @calls
            (function_definition) @definitions
            (function_definition declarator: (pointer_declarator)) @pointer
            (struct_specifier name: (type_identifier) !body) @bodyless""",
    "csharp": """(invocation_expression) @calls""",
}


def syntax(root: Path, language: str, paths: list[str]) -> Counter[str]:
    grammar = get_installed_language(LANGUAGES[language].tree_sitter_name)
    parser = Parser(grammar)
    query = Query(grammar, _PATTERNS[language])
    counts: Counter[str] = Counter()
    for path in paths:
        tree = parser.parse((root / path).read_bytes())
        counts["with_errors"] += int(tree.root_node.has_error)
        for tag, nodes in QueryCursor(query).captures(tree.root_node).items():
            counts[tag] += len(nodes)
    return counts


def sites(payload: dict[str, Any]) -> list[tuple[Any, ...]]:
    result = []
    for symbol in payload["symbols"]:
        for group in ("callers", "callees", "refs_in", "refs_out"):
            for handle, name, _, _, rows, *_ in symbol.get(group, []):
                for file, line, *details in rows:
                    result.append((group, handle, name, payload["files"][file], line, *details))
    return result


def sample(root: Path, connection: sqlite3.Connection) -> dict[str, Any]:
    index = SymbolIndex(db_path(root))
    count = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    rows = connection.execute(
        "SELECT id, name, handle FROM symbols WHERE kind IN ('function','method')"
    )
    selected = sorted(rows, key=lambda row: hashlib.sha256(row[0].encode()).digest())[:64]
    observations = {}
    for key, name, handle in selected:
        orient = orient_workspace(index, OrientRequest((name,)), workspace_root=root)
        response = inspect_symbols(index, InspectRequest((key,)), workspace_root=root)
        data = json.loads(response)
        symbol = data["symbols"][0]
        observations[key] = {
            "found": any(m["h"] == handle for m in json.loads(orient).get("matches", [])),
            "orient": len(count(orient)),
            "inspect": len(count(response)),
            "sites": sites(data),
            "source": symbol.get("src", {}).get("text", ""),
        }
    return observations


def roslyn(connection: sqlite3.Connection, manifest: Path) -> Counter[str]:
    edges = {
        (row[0], row[1], row[2]): row[3:]
        for row in connection.execute(
            "SELECT r.from_file_path,r.start_line,r.start_byte_col,r.resolution,"
            "r.from_symbol_id=r.to_symbol_id,s.file_path,s.start_line,s.end_line,s.kind "
            "FROM relations r LEFT JOIN symbols s ON s.id=r.to_symbol_id "
            "WHERE r.kind='references' AND r.usage_kind='invocation'"
        )
    }
    counts: Counter[str] = Counter()
    for text in manifest.read_text().splitlines():
        call = json.loads(text)
        if call["methodKind"] == "DelegateInvoke":
            counts["delegates"] += 1
            continue
        edge = edges.get((call["file"], call["line"], call["col"]))
        if edge is None:
            counts["missing_generic" if call["generic"] else "missing_" + call["form"]] += 1
            continue
        resolution, recursive, file, first, last, kind = edge
        if resolution not in ("exact", "scoped"):
            counts[resolution] += 1
            continue
        same = (
            file == call["target"]
            and first <= call["declaration"] <= last
            and kind in ("method", "function")
        )
        label = "match" if same else "mismatch"
        counts[f"{resolution}_{label}"] += 1
        if recursive:
            counts[f"self_{label}"] += 1
    return counts


def audit(root: Path, manifest: Path | None) -> dict[str, Any]:
    database = db_path(root)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        (language,) = [row[0] for row in connection.execute("SELECT DISTINCT language FROM files")]
        paths = [row[0] for row in connection.execute("SELECT path FROM files ORDER BY path")]
        return {
            "files": len(paths),
            "graph": graph(database),
            "syntax": syntax(root, language, paths),
            "symbols": dict(connection.execute("SELECT kind, COUNT(*) FROM symbols GROUP BY kind")),
            "resolutions": dict(
                connection.execute(
                    "SELECT resolution, COUNT(*) FROM relations "
                    "WHERE kind='references' GROUP BY resolution"
                )
            ),
            "call_kinds": LANGUAGES[language].call_usage_kinds,
            "roslyn": roslyn(connection, manifest) if manifest else None,
            "sample": sample(root, connection),
        }


def compare(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compare common stable IDs. Count repeated locations with multiplicity."""
    old, new = before["sample"], after["sample"]
    shared = old.keys() & new.keys()
    totals: Counter[str] = Counter()
    for key in shared:
        a, b = old[key], new[key]
        left, right = (Counter(map(tuple, item["sites"])) for item in (a, b))
        totals["lost_sites"] += (left - right).total()
        totals["added_sites"] += (right - left).total()
        totals["source_prefix_lost"] += int(not b["source"].startswith(a["source"]))
        for arm, item in (("before", a), ("after", b)):
            totals[arm + "_tokens"] += item["orient"] + item["inspect"]
            totals[arm + "_found"] += item["found"]
    return {
        "graph_equal": before["graph"] == after["graph"],
        "shared": len(shared),
        "only_before": len(old) - len(shared),
        "only_after": len(new) - len(shared),
        **totals,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--roslyn", type=Path)
    cli.add_argument("--against", type=Path, help="Compare with a saved audit")
    args = cli.parse_args()
    result = audit(args.root.resolve(strict=True), args.roslyn)
    if args.against:
        result["comparison"] = compare(json.loads(args.against.read_text()), result)
    print(json.dumps(result))
