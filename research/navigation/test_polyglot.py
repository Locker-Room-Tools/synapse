"""Small checks for the cross-language comparison and compiler join."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from research.navigation.polyglot import compare, roslyn, sites


def test_repeated_sites_and_nonoverlapping_samples() -> None:
    rows = sites(
        {
            "symbols": [{"callees": [["h", "Run", 0, 7, [[1, 8, "exact", "high", "invocation"]]]]}],
            "files": ["target.cs", "client.cs"],
        }
    )
    assert rows == [("callees", "h", "Run", "client.cs", 8, "exact", "high", "invocation")]
    item = dict(sites=rows * 2, source="abc", orient=9, inspect=15, found=True)
    old = {"graph": "same", "sample": {"one": item, "two": item}}
    new = {"graph": "same", "sample": {"one": dict(item, sites=rows, source="ab")}}
    delta = compare(old, new)
    assert delta["graph_equal"]
    assert delta["only_before"] == delta["shared"] == delta["source_prefix_lost"] == 1
    assert delta["lost_sites"] == 1 and not delta["added_sites"]
    assert delta["before_tokens"] == delta["after_tokens"] == 24


def test_roslyn_compares_distinct_byte_columns_and_external_targets(tmp_path: Path) -> None:
    manifest = tmp_path / "calls.jsonl"
    row = dict(
        file="a.cs",
        line=3,
        col=5,
        methodKind="Ordinary",
        generic=False,
        target="a.cs",
        declaration=2,
    )
    manifest.write_text(
        "\n".join(
            map(
                json.dumps,
                [
                    row,
                    dict(row, col=17, target=None, declaration=None),
                    dict(row, col=23, generic=True),
                    dict(row, methodKind="DelegateInvoke"),
                ],
            )
        )
    )
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.executescript("""
            CREATE TABLE symbols(id, file_path, start_line, end_line, kind);
            INSERT INTO symbols VALUES ('m', 'a.cs', 1, 4, 'method');
            CREATE TABLE relations(from_file_path, start_line, start_byte_col, resolution,
                from_symbol_id, to_symbol_id, kind, usage_kind);
            INSERT INTO relations VALUES
                ('a.cs',3,5,'exact','m','m','references','invocation'),
                ('a.cs',3,17,'scoped','m','m','references','invocation');
        """)
        assert roslyn(connection, manifest) == {
            "exact_match": 1,
            "self_match": 1,
            "scoped_mismatch": 1,
            "self_mismatch": 1,
            "missing_generic": 1,
            "delegates": 1,
        }
