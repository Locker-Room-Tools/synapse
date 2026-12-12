"""Cross-check newly scoped Python calls on a trusted, frozen source checkout."""

import argparse
import dis
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from types import CodeType
from unittest.mock import patch

from research.navigation.paths import graph, traverse
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, call_path, inspect_symbols
from synapse.core.workspace import db_path

_CHANGES = """
SELECT r.from_file_path, r.start_line, r.start_byte_col, r.to_name, target.start_line,
       old.resolution
FROM relations r
JOIN baseline.relations old ON old.from_file_path = r.from_file_path
    AND old.start_line = r.start_line AND old.start_byte_col = r.start_byte_col
    AND old.usage_kind = r.usage_kind AND old.to_name = r.to_name
JOIN symbols target ON target.id = r.to_symbol_id
WHERE r.from_file_path LIKE 'src/%' AND r.usage_kind = 'invocation'
    AND r.resolution = 'scoped' AND old.resolution NOT IN ('exact', 'scoped')
    AND target.language = 'python' AND target.kind = 'function'
    AND target.file_path = r.from_file_path
ORDER BY r.from_file_path, r.start_line, r.start_byte_col
"""


def audit(root: Path, baseline: Path) -> Counter[str]:
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("ATTACH DATABASE ? AS baseline", (baseline.as_uri() + "?mode=ro",))
        rows = db.execute(_CHANGES).fetchall()
    counts: Counter[str] = Counter()
    previous = ""
    for path, line, column, name, declaration, resolution in rows:
        if path != previous:
            module = compile((root / path).read_bytes(), path, "exec", dont_inherit=True)
            definitions = {
                (code.co_name, code.co_firstlineno)
                for code in module.co_consts
                if isinstance(code, CodeType)
            }
            loads: set[tuple[int, int, str]] = set()
            pending = [module]
            while pending:
                code = pending.pop()
                pending.extend(item for item in code.co_consts if isinstance(item, CodeType))
                opcode = "LOAD_NAME" if code is module else "LOAD_GLOBAL"
                for instr in dis.get_instructions(code):
                    pos = instr.positions
                    if instr.opname == opcode and pos and pos.lineno and pos.col_offset is not None:
                        loads.add((pos.lineno, pos.col_offset + 1, instr.argval))
            previous = path
        counts[resolution] += 1
        if (line, column, name) in loads and (name, declaration) in definitions:
            counts["matched"] += 1
        else:
            print(f"Unverified: {path}:{line}:{column} {name} -> {declaration}")
    if not counts:
        raise ValueError("No newly scoped production calls to compare")
    return counts


def retention(root: Path, baseline: Path) -> Counter[str]:
    with closing(sqlite3.connect(baseline.as_uri() + "?mode=ro", uri=True)) as db:
        edges = graph(db)
    before = SymbolIndex(baseline)
    after = SymbolIndex(db_path(root))
    counts: Counter[str] = Counter()
    vertices = set(edges).union(hop.callee for group in edges.values() for hop in group)
    for start in sorted(edges):
        targets, _ = traverse(edges, start, len(vertices), len(vertices))
        for end, path in targets.items():
            if not path:
                continue
            request = InspectRequest((start, end), mode="path")
            old, new = (
                json.loads(inspect_symbols(index, request, workspace_root=root))
                for index in (before, after)
            )
            counts[f"{old['status']} to {new['status']}"] += 1
            if old["status"] == "found" and new["status"] == "not-found":
                counts.update(new["coverage"]["limits_hit"])
                for size in (80, 96):
                    with patch.object(call_path, "MAX_NODES", size):
                        retry = json.loads(inspect_symbols(after, request, workspace_root=root))
                    if retry["status"] == "found":
                        counts[f"recovered at {size}"] += 1
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("baseline", type=Path)
    args = parser.parse_args()
    root = args.workspace.resolve(strict=True)
    baseline = args.baseline.resolve(strict=True)
    print(json.dumps({"sites": audit(root, baseline), "paths": retention(root, baseline)}))


if __name__ == "__main__":
    main()
