"""Compact symbol handles: derivation, storage, migration, and lookup."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from synapse.core.index import (
    SymbolIndex,
    VerifiedWindow,
    hash_source,
    is_symbol_handle,
    read_verified_source_window,
    symbol_handle,
)
from synapse.core.index import writes as writes_module
from synapse.core.models import Confidence, SourceFile, Symbol, SymbolKind
from tests.core.index.legacy_databases import write_legacy_database


def _symbol(symbol_id: str, name: str, file_path: str, *, line: int = 1) -> Symbol:
    return Symbol(
        id=symbol_id,
        language="python",
        kind=SymbolKind.FUNCTION,
        native_kind="function_definition",
        name=name,
        qualified_name=name,
        file_path=file_path,
        container_id=None,
        start_line=line,
        end_line=line + 1,
        start_byte=0,
        end_byte=10,
        signature=f"def {name}():",
        source="tree-sitter",
        confidence=Confidence.HIGH,
    )


def _add_file(index: SymbolIndex, file_path: str, symbols: list[Symbol]) -> None:
    index.upsert_file(
        SourceFile(
            id=file_path,
            path=file_path,
            language="python",
            project_root="/workspace",
            content_hash="hash",
            indexed_at="2026-01-01T00:00:00Z",
        )
    )
    index.replace_symbols_for_file(file_path, symbols)


def test_symbol_handle_is_stable_and_well_formed() -> None:
    """The digest is a fixed function of the stable ID: same input, same 24-char handle."""
    handle = symbol_handle("python:app/service.py:function:build_service:10")
    assert handle == "s_z0hMwyxH6530JqO8ymmmaw"
    assert is_symbol_handle(handle)
    assert not is_symbol_handle("s_short")
    assert not is_symbol_handle("python:app/service.py:function:build_service:10")
    assert not is_symbol_handle("x_z0hMwyxH6530JqO8ymmmaw")


def test_inserted_symbols_carry_their_handle(tmp_path: Path) -> None:
    """The write path stores the derived handle; lookup by handle round-trips."""
    index = SymbolIndex(tmp_path / "index.sqlite")
    symbol = _symbol("py:one", "alpha", "app/one.py")
    _add_file(index, "app/one.py", [symbol])

    with index.read_session() as reads:
        found = reads.get_symbols_by_handles([symbol_handle("py:one"), "s_" + "A" * 22])
    assert set(found) == {symbol_handle("py:one")}
    assert found[symbol_handle("py:one")].id == "py:one"


def test_symbols_table_migrates_v4_handle_column(tmp_path: Path) -> None:
    """Reopening a v4 database adds and backfills the handle column under a unique index."""
    database_path = tmp_path / "index.sqlite"
    write_legacy_database(
        database_path,
        user_version=4,
        symbols=[("py:legacy", "legacy")],
        with_handle_column=False,
    )

    reopened = SymbolIndex(database_path)

    with closing(sqlite3.connect(database_path)) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(symbols)")}
        indexes = {
            str(row[1]) for row in connection.execute("PRAGMA index_list(symbols)").fetchall()
        }
        stored = connection.execute("SELECT handle FROM symbols WHERE id = 'py:legacy'").fetchone()[
            0
        ]
    assert "handle" in columns
    assert "idx_symbols_handle" in indexes
    assert stored == symbol_handle("py:legacy")
    with reopened.read_session() as reads:
        found = reads.get_symbols_by_handles([symbol_handle("py:legacy")])
    assert found[symbol_handle("py:legacy")].name == "legacy"


def test_handle_backfill_is_idempotent(tmp_path: Path) -> None:
    """Opening the index repeatedly never rewrites or duplicates handles."""
    database_path = tmp_path / "index.sqlite"
    index = SymbolIndex(database_path)
    _add_file(index, "app/one.py", [_symbol("py:one", "alpha", "app/one.py")])

    SymbolIndex(database_path)
    SymbolIndex(database_path)

    with closing(sqlite3.connect(database_path)) as connection:
        rows = connection.execute("SELECT id, handle FROM symbols").fetchall()
    assert rows == [("py:one", symbol_handle("py:one"))]


def test_handle_collision_fails_indexing_explicitly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A digest collision violates the unique index and aborts the write."""
    index = SymbolIndex(tmp_path / "index.sqlite")
    monkeypatch.setattr(writes_module, "symbol_handle", lambda symbol_id: "s_" + "C" * 22)

    with pytest.raises(sqlite3.IntegrityError):
        _add_file(
            index,
            "app/one.py",
            [_symbol("py:one", "alpha", "app/one.py"), _symbol("py:two", "beta", "app/one.py")],
        )


def test_files_matching_path_orders_by_match_strength(tmp_path: Path) -> None:
    """Exact path beats path suffix beats substring; ties break on path."""
    index = SymbolIndex(tmp_path / "index.sqlite")
    for path in ("service.py", "app/service.py", "app/sub/service.py", "app/service_util.py"):
        _add_file(index, path, [_symbol(f"py:{path}", "decl", path)])

    with index.read_session() as reads:
        # Path-shaped term (it carries an extension): substring matching applies.
        exact_first, exact_page = reads.files_matching_path("service.py")
        substring, substring_page = reads.files_matching_path("service_util.py")
        bounded, bounded_page = reads.files_matching_path("service.py", limit=2)
        escaped, escaped_page = reads.files_matching_path("%")
    assert exact_first == ["service.py", "app/service.py", "app/sub/service.py"]
    assert exact_page["total"] == 3
    assert substring == ["app/service_util.py"]
    assert substring_page["total"] == 1
    # The bound withholds rows but never hides how many there were.
    assert len(bounded) == 2
    assert bounded_page["total"] == 3
    assert escaped == []
    assert escaped_page["total"] == 0


def test_files_matching_path_is_term_shape_aware(tmp_path: Path) -> None:
    """A bare word matches whole path components only; a path-shaped term may substring.

    Retrieval, the page total, and orientation's acceptance all read this one rule, so a
    response can no longer call a term unmatched while claiming matching files were
    omitted.
    """
    index = SymbolIndex(tmp_path / "index.sqlite")
    for path in ("service.py", "app/service.py", "app/service_util.py", "app/handler_noise.py"):
        _add_file(index, path, [_symbol(f"py:{path}", "decl", path)])

    with index.read_session() as reads:
        # Bare word that appears only mid-filename: not a path component, so no match.
        bare_substring, bare_page = reads.files_matching_path("handler")
        # Bare word that is a whole trailing component: matched.
        bare_component, component_page = reads.files_matching_path("service.py")
        # Same stem, but path-shaped (it carries a separator), so substring applies and
        # the mid-filename match the bare form rejected is now reachable.
        path_like, path_like_page = reads.files_matching_path("app/service_")

    assert bare_substring == []
    assert bare_page["total"] == 0
    assert bare_component == ["service.py", "app/service.py"]
    assert component_page["total"] == 2
    assert path_like == ["app/service_util.py"]
    assert path_like_page["total"] == 1


def test_verified_head_reads_bound_and_fail_closed(tmp_path: Path) -> None:
    """Head slices are bounded with a truncation flag and never serve drifted bytes."""
    source_path = tmp_path / "app" / "one.py"
    source_path.parent.mkdir(parents=True)
    source_path.write_text("\n".join(f"line {i}" for i in range(1, 11)), encoding="utf-8")
    content_hash = hash_source(source_path.read_bytes())
    wide = Symbol(
        id="py:wide",
        language="python",
        kind=SymbolKind.FUNCTION,
        native_kind="function_definition",
        name="wide",
        qualified_name="wide",
        file_path="app/one.py",
        container_id=None,
        start_line=2,
        end_line=9,
        start_byte=0,
        end_byte=10,
        signature=None,
        source="tree-sitter",
        confidence=Confidence.HIGH,
    )

    def _head(
        root: Path, symbol: Symbol, max_lines: int, expected_hash: str = content_hash
    ) -> VerifiedWindow:
        return read_verified_source_window(
            root,
            symbol,
            start_line=symbol.start_line,
            max_lines=max_lines,
            content_hash=expected_hash,
        )

    bounded = _head(tmp_path, wide, 3).slice
    assert bounded is not None
    assert bounded.text == "line 2\nline 3\nline 4"
    assert (bounded.start_line, bounded.end_line, bounded.truncated) == (2, 4, True)

    full = _head(tmp_path, wide, 40).slice
    assert full is not None
    assert full.truncated is False
    assert full.end_line == 9

    missing = _head(tmp_path / "elsewhere", wide, 3)
    assert missing.slice is None
    assert missing.stale is False

    drifted = _head(tmp_path, wide, 3, expected_hash="not-the-indexed-hash")
    assert drifted.slice is None
    assert drifted.stale is True

    stale = Symbol(
        id="py:stale",
        language="python",
        kind=SymbolKind.FUNCTION,
        native_kind="function_definition",
        name="stale",
        qualified_name="stale",
        file_path="app/one.py",
        container_id=None,
        start_line=99,
        end_line=120,
        start_byte=0,
        end_byte=10,
        signature=None,
        source="tree-sitter",
        confidence=Confidence.HIGH,
    )
    out_of_span = _head(tmp_path, stale, 3)
    assert out_of_span.slice is None
    assert out_of_span.stale is False


def test_verified_window_counts_lf_and_checks_for_an_extra_row(tmp_path: Path) -> None:
    symbol = _symbol("py:wide", "wide", "one.py", line=2)
    raw = b"skip\r\n\xff\rinside\xe2\x80\xa8\r\n\r\nafter\n"
    (tmp_path / symbol.file_path).write_bytes(raw)

    def window(limit: int) -> VerifiedWindow:
        return read_verified_source_window(
            tmp_path, symbol, start_line=2, max_lines=limit, content_hash=hash_source(raw)
        )

    first = window(1).slice
    assert first is not None
    assert (first.text, first.end_line, first.truncated) == ("\ufffd\rinside\u2028", 2, True)
    full = window(2).slice
    assert full is not None
    assert (full.text, full.end_line, full.truncated) == ("\ufffd\rinside\u2028\n", 3, False)
