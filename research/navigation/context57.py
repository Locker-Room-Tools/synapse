"""Offline variants for one hidden-handle retry and one weak reference site."""

import json
from pathlib import Path
from typing import Any

from synapse.core.index import ReadProjections, read_verified_source_window, symbol_handle
from synapse.core.models import SymbolKind

MAX_CHARS = 960


def site_excerpt(
    reads: ReadProjections, root: Path, lead: dict[str, Any], *, radius: int
) -> str | None:
    """Expose the spelling in context, never a candidate binding or a call chain."""
    if lead["same_name"] != 1 or radius not in (0, 1):
        return None
    h = lead["caller"]["h"]
    symbol = reads.get_symbols_by_handles([h]).get(h)
    line, column = lead["site"]
    if (
        symbol is None
        or not symbol.start_line <= line <= symbol.end_line
        or not column
        or column < 1
    ):
        return None
    digest = reads.content_hashes_by_path([symbol.file_path]).get(symbol.file_path)
    if not digest:
        return None
    first = max(symbol.start_line, line - radius)
    window = read_verified_source_window(
        root, symbol, start_line=first, max_lines=line + radius - first + 1, content_hash=digest
    ).slice
    if not window or window.end_line < line:
        return None
    text = window.text.split("\n")[line - first]
    spelling = lead["candidate"]["name"].encode()
    if not text.encode().startswith(spelling, column - 1):
        return None
    hint = {
        "status": "not-found",
        "coverage": {"exhaustive": False, "basis": "unverified-site"},
        "file": symbol.file_path,
        "line": line,
        "column": column,
        "first": first,
        "text": window.text,
    }
    raw = json.dumps(hint, ensure_ascii=False, separators=(",", ":"))
    return raw if len(raw) <= MAX_CHARS else None


def overload_page(reads: ReadProjections, path: str, name: str) -> str:
    """Compare a compact first page when the exact file and name are known."""
    symbols = [
        s
        for s in reads.list_symbols_for_file(path)
        if s.name == name and s.kind != SymbolKind.IMPORT
    ]
    symbols.sort(key=lambda s: (s.start_line, s.start_byte, s.id))
    rows: list[list[object]] = []

    def render() -> str:
        coverage = dict(
            scope="indexed-file-exact-name", total=len(symbols), omitted=len(symbols) - len(rows)
        )
        result = dict(
            file=path,
            name=name,
            fields=["h", "line", "signature_prefix"],
            rows=rows,
            coverage=coverage,
        )
        return json.dumps(result, ensure_ascii=False, separators=(",", ":"))

    if len(render()) > 3200:
        raise ValueError("File or term exceeds the comparison budget")
    for symbol in symbols:
        rows.append([symbol_handle(symbol.id), symbol.start_line, (symbol.signature or "")[:64]])
        if len(render()) > 3200:
            rows.pop()
            break
    return render()
