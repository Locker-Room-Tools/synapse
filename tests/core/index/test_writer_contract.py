"""`INDEX_WRITER_CONTRACT_VERSION` is a promise; this is what it promises.

The version is hand-maintained, so its only real failure mode is a write-path change
that breaks an invariant without a bump. Each invariant is asserted here, in the module
that names the constant, so such a change fails a test that points straight at it.
"""

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from synapse.core.index import INDEX_WRITER_CONTRACT_VERSION, SymbolIndex, symbol_handle
from synapse.core.models import Confidence, SourceFile, Symbol, SymbolKind


def _symbol(symbol_id: str, name: str, *, file_path: str, line: int = 1) -> Symbol:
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


def _index(tmp_path: Path, file_path: str = "app/one.py") -> SymbolIndex:
    index = SymbolIndex(tmp_path / "index.sqlite")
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
    return index


def test_the_declared_contract_version_is_a_plain_positive_integer() -> None:
    """Not a version string and not derived from the package version."""
    assert isinstance(INDEX_WRITER_CONTRACT_VERSION, int)
    assert not isinstance(INDEX_WRITER_CONTRACT_VERSION, bool)
    assert INDEX_WRITER_CONTRACT_VERSION >= 1


def test_contract_invariant_every_written_symbol_carries_its_derived_handle(
    tmp_path: Path,
) -> None:
    """Invariant one. Breaking this without bumping the version is the failure to catch."""
    index = _index(tmp_path)
    symbols = [_symbol("py:one", "alpha", file_path="app/one.py", line=1)]
    symbols.append(_symbol("py:two", "beta", file_path="app/one.py", line=5))

    index.replace_symbols_for_file("app/one.py", symbols)

    with closing(sqlite3.connect(tmp_path / "index.sqlite")) as connection:
        rows = connection.execute("SELECT id, handle FROM symbols").fetchall()
    assert {str(row[0]): str(row[1]) for row in rows} == {
        "py:one": symbol_handle("py:one"),
        "py:two": symbol_handle("py:two"),
    }


def test_contract_invariant_file_replacement_removes_superseded_symbols(tmp_path: Path) -> None:
    """No superseded row survives a file replacement."""
    index = _index(tmp_path)
    index.replace_symbols_for_file(
        "app/one.py", [_symbol("py:one", "alpha", file_path="app/one.py")]
    )

    index.replace_symbols_for_file(
        "app/one.py", [_symbol("py:two", "beta", file_path="app/one.py", line=5)]
    )

    with closing(sqlite3.connect(tmp_path / "index.sqlite")) as connection:
        rows = connection.execute("SELECT id FROM symbols").fetchall()
    assert [str(row[0]) for row in rows] == ["py:two"]


def test_contract_invariant_persisted_handles_are_unique(tmp_path: Path) -> None:
    """Invariant three, enforced by the file rather than by the writer's good intentions."""
    with closing(sqlite3.connect(SymbolIndex(tmp_path / "index.sqlite").db_path)) as connection:
        indexes = {
            str(row[1]): bool(row[2])
            for row in connection.execute("PRAGMA index_list(symbols)").fetchall()
        }
    assert indexes["idx_symbols_handle"] is True


def _incremental(index: SymbolIndex, symbols: list[Symbol]) -> None:
    with index.transaction() as connection:
        connection.execute("BEGIN IMMEDIATE")
        index.replace_symbols_for_file(
            "app/one.py", symbols, connection=connection, reconcile_references=True
        )


def test_ordered_replacement_skips_stable_rows_and_only_updates_locations(tmp_path: Path) -> None:
    index = _index(tmp_path)
    path = "app/one.py"
    a, b, c = [_symbol(name, name, file_path=path) for name in ("alpha", "beta", "gamma")]
    index.replace_symbols_for_file(path, [a, b])
    with index.transaction() as db:
        db.executescript("""
            CREATE TABLE changes(op TEXT, id TEXT);
            CREATE TRIGGER record_insert AFTER INSERT ON symbols
            BEGIN INSERT INTO changes VALUES('add', new.id); END;
            CREATE TRIGGER record_delete AFTER DELETE ON symbols
            BEGIN INSERT INTO changes VALUES('remove', old.id); END;
            CREATE TRIGGER record_update AFTER UPDATE ON symbols
            BEGIN INSERT INTO changes VALUES('update', new.id); END;
        """)
    shifted = replace(b, start_line=2, end_line=3, start_byte=50, end_byte=80, signature=None)
    _incremental(index, [a, shifted, c])
    _incremental(index, [a, shifted, c])
    _incremental(index, [a, shifted])
    with index.transaction() as db:
        assert [tuple(row) for row in db.execute("SELECT * FROM changes")] == [
            ("update", "beta"),
            ("add", "gamma"),
            ("remove", "gamma"),
        ]
        db.execute("INSERT INTO symbols_fts(symbols_fts, rank) VALUES ('integrity-check', 1)")
    assert index.list_symbols_for_file(path) == [a, shifted]
    assert not index.search_symbols("gamma")
    _incremental(index, [c, a, shifted])
    with index.transaction() as db:
        assert [row[0] for row in db.execute("SELECT id FROM symbols ORDER BY rowid")] == [
            "gamma",
            "alpha",
            "beta",
        ]
    _incremental(index, [])
    assert not index.search_symbols("alpha")


def test_retention_rejects_duplicate_ids_and_rolls_back(tmp_path: Path) -> None:
    index = _index(tmp_path)
    path = "app/one.py"
    a = _symbol("alpha", "alpha", file_path=path)
    b = _symbol("beta", "beta", file_path=path)
    index.replace_symbols_for_file(path, [a, b])
    with pytest.raises(sqlite3.IntegrityError):
        _incremental(index, [replace(a, end_byte=20), a])
    assert index.list_symbols_for_file(path) == [a, b]
    assert index.search_symbols("beta") == [b]


def test_version_seven_migrates_fts_trigger_and_keeps_search_current(tmp_path: Path) -> None:
    index = _index(tmp_path)
    path = "app/one.py"
    a = _symbol("alpha", "alpha", file_path=path)
    index.replace_symbols_for_file(path, [a])
    with index.transaction() as db:
        db.executescript("""
            DROP TRIGGER symbols_fts_after_update;
            CREATE TRIGGER symbols_fts_after_update AFTER UPDATE ON symbols
            BEGIN SELECT RAISE(ABORT, 'unexpected old trigger'); END;
            PRAGMA user_version=7;
        """)
    for _ in range(2):
        reopened = SymbolIndex(index.db_path)
        with reopened.transaction() as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] >= 8
            before = db.total_changes
            db.execute("UPDATE symbols SET end_byte=end_byte+1, signature=NULL")
            assert db.total_changes - before == 1
            db.execute("INSERT INTO symbols_fts(symbols_fts, rank) VALUES ('integrity-check', 1)")
    with index.transaction() as db:
        for statement in (
            "UPDATE symbols SET qualified_name=NULL",
            "UPDATE symbols SET name='bravo', qualified_name='BravoNamespace'",
            "UPDATE symbols SET file_path='another.py'",
            "UPDATE symbols SET rowid=rowid+1",
        ):
            db.execute(statement)
            db.execute("INSERT INTO symbols_fts(symbols_fts, rank) VALUES ('integrity-check', 1)")
    assert not index.search_symbols("alpha")
    assert [s.id for s in index.search_symbols("bravo")] == ["alpha"]


def test_same_id_cannot_keep_stale_fields_or_handle(tmp_path: Path) -> None:
    index = _index(tmp_path)
    path = "app/one.py"
    a = _symbol("alpha", "alpha", file_path=path)
    b = _symbol("beta", "beta", file_path=path)
    index.replace_symbols_for_file(path, [a, b])
    with index.transaction() as db:
        db.execute("UPDATE symbols SET handle=? WHERE id='alpha'", (symbol_handle("wrong"),))
    changed = replace(b, qualified_name="Renamed.beta", container_id="alpha")
    _incremental(index, [a, changed])
    with index.transaction() as db:
        assert db.execute("SELECT handle FROM symbols WHERE id='alpha'").fetchone()[
            0
        ] == symbol_handle(a.id)
        db.execute("INSERT INTO symbols_fts(symbols_fts, rank) VALUES ('integrity-check', 1)")
    assert index.search_symbols("Renamed") == [changed]
