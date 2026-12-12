"""Audit TypeScript invocation shapes and changed targets across two frozen indexes."""

import argparse
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from tree_sitter import Parser

from synapse.core.languages import get_installed_language
from synapse.core.workspace import db_path


def audit(root: Path, previous: Path) -> None:
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("ATTACH DATABASE ? AS old", (previous.as_uri() + "?mode=ro",))
        rows = db.execute(
            """
            SELECT a.from_file_path, a.start_line, a.start_byte_col, a.to_name,
                   a.resolution, s.kind, s.file_path, b.resolution,
                   b.to_symbol_id IS a.to_symbol_id, s.start_byte, s.end_byte
            FROM relations a LEFT JOIN symbols s ON s.id=a.to_symbol_id
            LEFT JOIN old.relations b ON a.from_file_path=b.from_file_path
                AND a.start_line=b.start_line AND a.start_byte_col=b.start_byte_col
                AND b.usage_kind='invocation'
            WHERE a.from_file_path LIKE '%.ts' AND a.usage_kind='invocation'
            ORDER BY 1, 2, 3
            """
        ).fetchall()

    parser = Parser(get_installed_language("typescript"))
    last_file = None
    shapes: Counter[tuple[str, str]] = Counter()
    promoted: Counter[tuple[str, str, str, str]] = Counter()
    changed: Counter[tuple[str, str, str]] = Counter()
    scopes: Counter[tuple[str, str]] = Counter()
    for file, line, col, name, resolution, kind, target, old, same, start, end in rows:
        if file != last_file:
            tree = parser.parse((root / file).read_bytes())
            last_file = file
        point = (line - 1, col - 1)
        node = tree.root_node.descendant_for_point_range(point, point)
        if node is None or node.text != name.encode() or node.parent is None or old is None:
            raise ValueError(f"Unmatched site at {file}:{line}:{col}")
        if node.type == "identifier":
            shape = "bare"
        elif node.type == "property_identifier":
            receiver = node.parent.child_by_field_name("object")
            shape = "this" if receiver is not None and receiver.type == "this" else "external"
        else:
            raise ValueError(f"Unexpected {node.type} at {file}:{line}:{col}")
        shapes[shape, resolution] += 1
        if resolution == "scoped" and old != "scoped":
            promoted[shape, old, kind, "local" if file == target else "import"] += 1
            scope = "import"
            if file == target:
                declaration = tree.root_node.descendant_for_byte_range(start, end)
                if declaration is None or declaration.parent is None:
                    raise ValueError(f"Missing target at {file}:{start}")
                block = declaration.parent
                scope = block.type
                if scope == "statement_block" and not (
                    block.start_byte <= node.start_byte < block.end_byte
                ):
                    raise ValueError(f"Out-of-block call at {file}:{line}:{col}")
            scopes[scope, "test" if file.startswith("test/") else "other"] += 1
        if old == "scoped" and (not same or resolution != old):
            changed[shape, kind, resolution] += 1
    print(len(rows), shapes, promoted, changed, scopes, sep="\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("workspace", type=Path)
    cli.add_argument("previous", type=Path, help="Previous SQLite database for the same sources")
    args = cli.parse_args()
    audit(args.workspace.resolve(strict=True), args.previous.resolve(strict=True))
