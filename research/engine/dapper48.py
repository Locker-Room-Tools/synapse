"""Reproduce the conditional C# argument error and check both Dapper controls."""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import tree_sitter_c_sharp
from tree_sitter import Language, Node, Parser

from research.engine.multi45 import prepare, snapshot
from synapse.core.indexing import index_workspace, parse_source
from synapse.core.watch.worker import WatchWorker

MINIMAL = b"f(1\n#if X\n+2\n#endif\n);"
WINDOW = b"41\r\n#if NET6_0_OR_GREATER\r\n                + 4 // {Date|Time}Only[?]\r\n#endif"
GRAMMAR = Language(tree_sitter_c_sharp.language())


def errors(node: Node) -> list[tuple[int, bytes | None]]:
    if node.is_error or node.is_missing:
        return [(node.start_point.row + 1, node.text)]
    return [item for child in node.children if child.has_error for item in errors(child)]


def branch(data: bytes, enabled: bool) -> bytes:
    """Hold byte positions constant for this one conditional arithmetic expression."""
    assert data.count(WINDOW) == 1
    control = bytearray(c if c in (10, 13) else 32 for c in WINDOW)
    control[:2] = b"41"
    if enabled:
        at = WINDOW.index(b"+ 4")
        control[at : at + 3] = b"+ 4"
    return data.replace(WINDOW, control)


def compare(archives: Path, root: Path) -> None:
    prepare(archives, "Dapper", root)
    name = "Dapper/SqlMapper.cs"
    target = root / name
    original = target.read_bytes()
    parsed = parse_source(target, "csharp", original, root)
    print("Symbols and raw references", len(parsed.symbols), len(parsed.references))
    baseline = None
    for data in (original, branch(original, False), branch(original, True)):
        problems = errors(Parser(GRAMMAR).parse(data).root_node)
        assert problems == ([(208, b"41")] if data == original else [])
        assert parse_source(target, "csharp", data, root) == parsed
        target.write_bytes(data)
        stats = index_workspace(root, force=True)
        assert not stats.failed_files
        worker = WatchWorker(root)
        state = snapshot(worker, name)
        graph = (state["symbols"], state["relations"])
        with worker.index.transaction() as connection:
            count = connection.execute("SELECT COUNT(*) FROM relations").fetchone()[0]
        print(problems, stats.total_files, stats.total_symbols, count, graph)
        if baseline is None:
            baseline = graph
        assert graph == baseline


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archives", type=Path, nargs="?")
    args = cli.parse_args()
    print(Parser(GRAMMAR).parse(MINIMAL).root_node)
    if args.archives:
        with TemporaryDirectory() as temp:
            os.environ.update(SYNAPSE_DATA_DIR=temp + "/data", SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
            compare(args.archives, Path(temp).resolve() / "root")
