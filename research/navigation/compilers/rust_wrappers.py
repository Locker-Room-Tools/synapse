"""Audit unique-name hints competing with function tokens inside Rust macros."""

import argparse
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from tree_sitter import Parser, Query, QueryCursor

from research.navigation.compilers.cross_file import rust_sites
from synapse.core.languages import get_installed_language
from synapse.core.workspace import db_path

# Only direct children. Nested tokens can contain arbitrary input to another macro.
_TOKENS = '(macro_invocation (token_tree "fn" . (identifier) @name))'


def hidden_names(sources: list[Path]) -> set[str]:
    """Collect possible competitors without inventing declarations or expanding macros."""
    language = get_installed_language("rust")
    parser = Parser(language)
    cursor = QueryCursor(Query(language, _TOKENS))
    return {
        (node.text or b"").decode("utf-8", "replace")
        for path in sources
        for node in cursor.captures(parser.parse(path.read_bytes()).root_node).get("name", ())
    }


def audit(root: Path, dump: Path) -> Counter[str]:
    """Test a name veto against the same cross-file compiler sites as cycle 39."""
    results: Counter[str] = Counter()
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        names = hidden_names(
            [root / path for (path,) in db.execute("SELECT path FROM files WHERE language='rust'")]
        )
        results["names"] = len(names)
        for method, name, count in db.execute(
            """SELECT resolution, to_name, count(*) FROM relations
               WHERE kind='references' GROUP BY resolution,to_name"""
        ):
            if method == "unique-name" and name in names:
                results["at_risk"] += count
        for site, path, line in rust_sites(root, dump):
            rows = db.execute(
                """SELECT r.to_name, s.file_path, s.start_line, s.end_line, s.kind
                   FROM relations r JOIN symbols s ON s.id = r.to_symbol_id
                   WHERE r.kind='references' AND r.from_file_path=?
                   AND r.start_line=? AND r.start_byte_col=? AND r.resolution='unique-name'""",
                (site.file, site.line, site.column),
            ).fetchall()
            if len(rows) == 1:
                name, target, start, end, kind = rows[0]
                hit = kind == "function" and path == target and start <= line <= end
                results[("veto_" if name in names else "keep_") + ("hit" if hit else "miss")] += 1
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("dump", type=Path)
    args = cli.parse_args()
    print(audit(args.root.resolve(), args.dump))
