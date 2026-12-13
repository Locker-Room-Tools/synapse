"""Measure build-dependent losses from vetoing Rust unique-name hints."""

import argparse
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

from tree_sitter import Node, Parser

from research.navigation.compilers.cross_file import rust_sites
from research.navigation.compilers.rust_calls import Site
from research.navigation.compilers.rust_wrappers import hidden_names
from synapse.core.languages import get_installed_language
from synapse.core.workspace import db_path


def _bindings(node: Node) -> set[str]:
    if node.type == "scoped_use_list":
        group = node.child_by_field_name("list")
        return set().union(*map(_bindings, group.named_children)) if group else set()
    if node.type == "scoped_identifier":
        node = node.child_by_field_name("name") or node
    if node.type == "use_as_clause":
        node = node.child_by_field_name("alias") or node
    return {(node.text or b"").decode()} if node.type == "identifier" else set()


def guards(root: Path, paths: list[Path]) -> tuple[set[str], set[tuple[str, str]]]:
    """Collect conventional test module paths and imports guarded both ways."""
    parser = Parser(get_installed_language("rust"))
    modules: set[str] = set()
    test: set[tuple[str, str]] = set()
    normal: set[tuple[str, str]] = set()
    for path in paths:
        relative = path.relative_to(root)
        for node in parser.parse(path.read_bytes()).root_node.named_children:
            attrs = node.child_by_field_name("attributes")
            if attrs is None or attrs.text not in (b"#[cfg(test)]", b"#[cfg(not(test))]"):
                continue
            is_test = attrs.text == b"#[cfg(test)]"
            if node.type == "mod_item" and is_test and not node.child_by_field_name("body"):
                name = node.child_by_field_name("name")
                if name and name.text:
                    base = (
                        relative.parent
                        if path.stem in ("lib", "main", "mod")
                        else relative.with_suffix("")
                    )
                    module = base / name.text.decode()
                    modules.update((str(module.with_suffix(".rs")), str(module / "mod.rs")))
            if node.type == "use_declaration" and (arg := node.child_by_field_name("argument")):
                (test if is_test else normal).update(
                    (str(relative), name) for name in _bindings(arg)
                )
    return modules, test & normal


class Hint(NamedTuple):
    name: str
    kind: str
    file: str
    start: int
    end: int

    def matches(self, path: str, line: int) -> bool:
        return self.kind == "function" and path == self.file and self.start <= line <= self.end


def unique_hint(db: sqlite3.Connection, site: Site) -> Hint | None:
    rows = db.execute(
        """SELECT r.resolution,r.to_name,s.kind,s.file_path,s.start_line,s.end_line
           FROM relations r LEFT JOIN symbols s ON s.id=r.to_symbol_id
           WHERE r.kind='references' AND r.from_file_path=?
           AND r.start_line=? AND r.start_byte_col=?""",
        (site.file, site.line, site.column),
    ).fetchall()
    if len(rows) != 1 or rows[0][0] != "unique-name":
        return None
    return Hint(*rows[0][1:])


def audit(root: Path, dump: Path) -> Counter[str]:
    results: Counter[str] = Counter()
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        paths = [
            root / path for (path,) in db.execute("SELECT path FROM files WHERE language='rust'")
        ]
        modules, paired = guards(root, paths)
        hidden = hidden_names(paths)
        for site, path, line in rust_sites(root, dump):
            hint = unique_hint(db, site)
            if hint is None:
                results["other"] += 1
                continue
            bucket = "keep"
            if hint.kind == "function" and hint.name in hidden and hint.file in modules:
                bucket = "paired" if (site.file, hint.name) in paired else "module"
            hit = hint.matches(path, line)
            results[bucket + ("_hit" if hit else "_miss")] += 1
    if not results:
        raise ValueError("No cross-file compiler sites. Check the dump and root.")
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("dump", type=Path)
    args = cli.parse_args()
    print(audit(args.root.resolve(), args.dump))
