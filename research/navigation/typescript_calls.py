"""Audit TypeScript invocation shapes and changed targets across two frozen indexes."""

import argparse
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from tree_sitter import Node, Parser

from synapse.core.languages import get_installed_language
from synapse.core.workspace import db_path


def _direct_base_method(call: Node, target: Node) -> bool:
    caller: Node | None = call
    while caller is not None and caller.type != "method_definition":
        caller = caller.parent
    if caller is None or caller.parent is None or target.parent is None:
        return False
    derived, base = caller.parent.parent, target.parent.parent
    if derived is None or base is None or target.type != "method_definition":
        return False
    method = target.child_by_field_name("name")
    name = base.child_by_field_name("name")
    if name is None or method is None or call.text != method.text:
        return False
    heritage = next((c for c in derived.named_children if c.type == "class_heritage"), None)
    if heritage is None:
        return False
    extends = next((c for c in heritage.named_children if c.type == "extends_clause"), None)
    if extends is None or [n.text for n in extends.children_by_field_name("value")] != [name.text]:
        return False
    return any(c.type == "static" for c in caller.children) == any(
        c.type == "static" for c in target.children
    )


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
            shape = (
                receiver.type
                if receiver is not None and receiver.type in {"this", "super"}
                else "external"
            )
        else:
            raise ValueError(f"Unexpected {node.type} at {file}:{line}:{col}")
        shapes[shape, resolution] += 1
        if resolution == "scoped" and old != "scoped":
            promoted[shape, old, kind, "local" if file == target else "import"] += 1
            scope = "import"
            if shape == "super" and file != target:
                raise ValueError(f"Unexpected cross-file super call at {file}:{line}:{col}")
            if file == target:
                declaration = tree.root_node.descendant_for_byte_range(start, end)
                if declaration is None or declaration.parent is None:
                    raise ValueError(f"Missing target at {file}:{start}")
                if shape == "super" and not _direct_base_method(node, declaration):
                    raise ValueError(f"Unexpected super target at {file}:{line}:{col}")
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
