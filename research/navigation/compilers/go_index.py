"""Audit indexed package calls against one or more physical go/types site dumps."""

import argparse
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from research.navigation.compilers.go_package import Edge, compare
from research.navigation.compilers.rust_calls import Site
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path


def indexed(root: Path) -> dict[Site, Edge]:
    with TemporaryDirectory() as work:
        workspace = Path(work).resolve()
        sources = {p.name: p.read_bytes() for p in root.glob("*.go") if p.is_file()}
        if not sources:
            raise ValueError(f"No Go source files under {root}")
        for name, source in sources.items():
            (workspace / name).write_bytes(source)
        index_workspace(workspace, force=True)
        predictions: dict[Site, Edge] = {}
        with closing(sqlite3.connect(db_path(workspace))) as db:
            rows = db.execute(
                """
                SELECT r.from_file_path, r.start_line, r.start_byte_col, s.start_byte,
                       t.name, t.file_path, t.start_byte
                FROM relations r JOIN symbols s ON s.id = r.from_symbol_id
                JOIN symbols t ON t.id = r.to_symbol_id
                WHERE r.usage_kind = 'invocation' AND s.file_path != t.file_path
                """
            )
            for path, line, col, caller, name, target, start in rows:
                site = Site(path, line, col)
                prefix = re.match(rb"func\s+", sources[target][start:])
                if site in predictions or not prefix:
                    raise ValueError(f"Check declaration or duplicate at {site}")
                offset = start + prefix.end()
                if not sources[target].startswith(name.encode(), offset):
                    raise ValueError(f"Cannot locate declaration at {site}")
                predictions[site] = name, caller, target, offset
        return predictions


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("dumps", type=Path, nargs="+")
    args = cli.parse_args()
    edges = indexed(args.root)
    for dump in args.dumps:
        print(dump.name, compare(edges, dump))
