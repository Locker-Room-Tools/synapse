"""Replay known call sites on a frozen, locally indexed workspace."""

import argparse
import json
import random
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from research.navigation.pilot import open_sequential
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_path

# Fix the split at the original 40-line head even if future defaults change.
SITES = """
SELECT s.id, MAX(r.start_line)
FROM relations AS r JOIN symbols AS s ON r.from_symbol_id = s.id
WHERE r.kind = 'references' AND r.usage_kind = 'invocation'
  AND r.resolution IN ('exact', 'scoped') AND r.to_symbol_id IS NOT NULL
  AND s.kind IN ('function', 'method')
  AND r.start_line BETWEEN s.start_line AND s.end_line
  AND (r.start_line - s.start_line >= 40) = ?
GROUP BY s.id ORDER BY s.id
"""


def compare(index: SymbolIndex, root: Path, symbol_id: str, line: int) -> dict[str, object]:
    symbol = index.get_symbol(symbol_id)
    if symbol is None:
        raise ValueError(f"Unknown caller {symbol_id}")
    source = (root / symbol.file_path).read_bytes().decode("utf-8").replace("\r\n", "\n")
    expected = source.split("\n")[line - 1]
    handle = symbol_handle(symbol.id)
    previous = open_sequential(index, root, symbol, line)
    focused = open_sequential(index, root, symbol, line, focus="source")
    direct = inspect_symbols(
        index, InspectRequest(symbols=(handle,), line=line), workspace_root=root
    )
    window = json.loads(direct)["window"]
    start, end = window["lines"]
    if (
        window["h"] != handle
        or window["file"] != symbol.file_path
        or window["line"] != line
        or not symbol.start_line <= start <= line <= end <= symbol.end_line
        or window["omitted_before"] != start - symbol.start_line
        or window["omitted_after"] != symbol.end_line - end
        or window["text"].split("\n")[line - start] != expected
        or previous.line != expected
        or focused.line != expected
    ):
        raise ValueError(f"Evidence mismatch at {symbol.file_path}:{line}")
    return {
        "caller": handle,
        "file": symbol.file_path,
        "line": line,
        "sequential_requests": previous.requests,
        "sequential_chars": previous.response_chars,
        "source_requests": focused.requests,
        "source_chars": focused.response_chars,
        "direct_requests": 1,
        "direct_chars": len(direct),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    root = parser.parse_args().workspace.resolve(strict=True)
    database = db_path(root)
    with TemporaryDirectory() as temp:
        snapshot = Path(temp) / "snapshot.sqlite"
        with (
            closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source,
            closing(sqlite3.connect(snapshot)) as backup,
        ):
            source.backup(backup)
        replay(snapshot, root)


def replay(snapshot: Path, root: Path) -> None:
    with closing(sqlite3.connect(snapshot)) as db:
        rng = random.Random(822)
        groups = [rng.sample(db.execute(SITES, (far,)).fetchall(), 16) for far in (0, 1)]
    index = SymbolIndex(snapshot)
    for label, sites in zip(("head", "distant"), groups, strict=True):
        for caller, line in sites:
            print(json.dumps({"group": label, **compare(index, root, caller, line)}))


if __name__ == "__main__":
    main()
