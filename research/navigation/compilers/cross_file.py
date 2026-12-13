"""Measure indexed evidence for cross-file calls in go/types TSV or rustc HIR."""

import argparse
import re
import sqlite3
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

from research.navigation.compilers.rust_calls import _PATH, _SIG, Site, owners
from synapse.core.workspace import db_path


def go_sites(dump: Path) -> Iterator[tuple[Site, str, int]]:
    for row in dump.read_text().splitlines():
        file, line, col, _, kind, target, decl = row.split("\t")
        if kind == "local-function" and file != target:
            yield Site(file, int(line), int(col)), target, int(decl)


def rust_sites(root: Path, dump: Path) -> Iterator[tuple[Site, str, int]]:
    prefix = f"/{root.name}/src/"
    definitions: dict[str, tuple[str, int]] = {}
    uses: list[tuple[str, int, int, str]] = []
    for owner, body in owners(dump):
        if (sig := _SIG.search(body)) and prefix in sig[1]:
            definitions[owner] = sig[1].rpartition(prefix)[2], int(sig[2])
        for call in _PATH.finditer(body):
            if call[4] == "Fn" and call[5].startswith("0:") and prefix in call[1]:
                uses.append((call[1].rpartition(prefix)[2], int(call[2]), int(call[3]), call[5]))

    for file, line, column, callee in uses:
        if callee not in definitions:
            continue
        target, decl = definitions[callee]
        if file == target:
            continue
        text = (root / file).read_text().split("\n")[line - 1]
        # Only join literal paths. The index stores the leaf's byte column.
        if path := re.match(r"(?:\w+::)*(\w+)(?=\s*(?:\(|::<))", text[column - 1 :]):
            offset = column - 1 + path.start(1)
            yield Site(file, line, len(text[:offset].encode()) + 1), target, decl


def audit(root: Path, dump: Path) -> Counter[str]:
    sites = rust_sites(root, dump) if dump.suffix == ".hir" else go_sites(dump)
    counts: Counter[str] = Counter()
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        for site, target, line in sites:
            rows = db.execute(
                """SELECT r.resolution, r.usage_kind, s.file_path, s.start_line, s.end_line, s.kind
                   FROM relations r LEFT JOIN symbols s ON s.id = r.to_symbol_id
                   WHERE r.kind='references' AND r.from_file_path=?
                   AND r.start_line=? AND r.start_byte_col=?""",
                (site.file, site.line, site.column),
            ).fetchall()
            if len(rows) != 1:
                counts["multiple" if rows else "missing"] += 1
                continue
            resolution, usage, path, start, end, kind = rows[0]
            key = resolution
            if path:
                hit = kind == "function" and target == path and start <= line <= end
                key += "_hit" if hit else "_miss"
            if usage == "invocation":
                key += "_call"
            counts[key] += 1
    if not counts:
        raise ValueError("No cross-file compiler sites. Check the dump and root.")
    return counts


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("dump", type=Path)
    args = cli.parse_args()
    result = audit(args.root.resolve(), args.dump)
    print(args.root.name, result.total(), dict(result))
