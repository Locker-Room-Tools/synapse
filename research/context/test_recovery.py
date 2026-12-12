"""Check indexed recovery bounds and rejection of stale file contents."""

from dataclasses import replace
from pathlib import Path

from research.context.recovery import recover
from synapse.core.index import symbol_handle
from synapse.core.indexing import hash_source
from synapse.core.models import SymbolKind
from tests.core.navigation.builders import add_file, build_index, make_symbol


def test_recover_preserves_aliased_statement_and_counts_omissions(tmp_path: Path) -> None:
    index = build_index(tmp_path)
    path = "app.py"
    source = "# λ\n".encode()
    symbols = []
    for i in range(5):
        statement = f"from lib import (\n    value as v{i},\n)"
        first = 2 + i * 3
        symbol = make_symbol(
            str(i), "lib", path, kind=SymbolKind.IMPORT, line=first, end_line=first + 2
        )
        symbols.append(
            replace(symbol, start_byte=len(source), end_byte=len(source) + len(statement))
        )
        source += statement.encode() + b"\n"
    add_file(index, path, symbols, content_hash=hash_source(source))
    with index.read_session() as reads:
        result = recover(reads.connection, path, "lib", source)
        assert result["imports"][0] == {
            "h": symbol_handle("0"),
            "lines": [2, 4],
            "text": "from lib import (\n    value as v0,\n)",
        }
        assert len(result["imports"]) == 4
        assert result["omitted"] == 1
        stale = recover(reads.connection, path, "lib", source + b" ")
        assert stale["imports"] == []
        assert stale["omitted"] == 5
        assert stale["rejected"] == "stale"
        assert recover(reads.connection, path, "other", source)["indexed"] == 0
