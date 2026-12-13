"""Connection-explicit SQLite index writes."""

import sqlite3
from collections.abc import Iterable, Sequence
from itertools import chain, islice, zip_longest

from synapse.core.index.handles import symbol_handle
from synapse.core.index.schema import SYMBOL_COLUMNS
from synapse.core.models import Relation, RelationKind, SourceFile, Symbol


def _relation_rows(file_id: str, relations: Iterable[Relation]) -> list[tuple[object, ...]]:
    return [
        (
            relation.id,
            file_id,
            str(relation.kind),
            relation.from_symbol_id,
            relation.to_symbol_id,
            relation.from_file_path,
            relation.to_file_path,
            relation.to_name,
            relation.source,
            str(relation.confidence),
            relation.start_line,
            relation.start_byte_col,
            str(relation.resolution) if relation.resolution is not None else None,
            relation.usage_kind,
            relation.to_qualified_name,
        )
        for relation in relations
    ]


_RELATION_COLUMNS = """
    id, file_id, kind, from_symbol_id, to_symbol_id, from_file_path,
    to_file_path, to_name, source, confidence, start_line, start_byte_col, resolution,
    usage_kind, to_qualified_name
"""
_RELATION_INSERT = f"INSERT OR REPLACE INTO relations ({_RELATION_COLUMNS}) VALUES "
_RELATION_COLUMN_COUNT = 15
_RELATION_PLACEHOLDERS = "(" + ", ".join("?" * _RELATION_COLUMN_COUNT) + ")"
# Reuse the same prepared statements across files with different relation counts.
_RELATION_BATCH_STATEMENTS = tuple(
    (size, _RELATION_INSERT + ", ".join([_RELATION_PLACEHOLDERS] * size))
    for size in (64, 32, 16, 8, 4, 2, 1)
)


def _insert_relation_rows(
    connection: sqlite3.Connection,
    rows: Sequence[tuple[object, ...]],
) -> None:
    if not rows:
        return
    variable_limit = connection.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER)
    max_batch_size = variable_limit // _RELATION_COLUMN_COUNT
    if max_batch_size < 2:
        connection.executemany(_RELATION_INSERT + _RELATION_PLACEHOLDERS, rows)
        return
    remaining = len(rows)
    pending = iter(rows)
    for batch_size, statement in _RELATION_BATCH_STATEMENTS:
        if batch_size > max_batch_size:
            continue
        batch_count, remaining = divmod(remaining, batch_size)
        for _ in range(batch_count):
            connection.execute(statement, tuple(chain.from_iterable(islice(pending, batch_size))))
        if remaining == 0:
            break


def set_meta(connection: sqlite3.Connection, key: str, value: str) -> None:
    """Insert or update one index metadata entry."""
    connection.execute("INSERT OR REPLACE INTO index_meta (key, value) VALUES (?, ?)", (key, value))


def upsert_file(connection: sqlite3.Connection, source_file: SourceFile) -> None:
    """Insert or update a tracked source file record."""
    connection.execute(
        """
        INSERT INTO files (id, path, language, project_root, content_hash, indexed_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(path) DO UPDATE SET
            id = excluded.id,
            language = excluded.language,
            project_root = excluded.project_root,
            content_hash = excluded.content_hash,
            indexed_at = excluded.indexed_at
        """,
        (
            source_file.id,
            source_file.path,
            source_file.language,
            source_file.project_root,
            source_file.content_hash,
            source_file.indexed_at,
        ),
    )


def _symbol_tail(
    connection: sqlite3.Connection, file_id: str, rows: list[tuple[object, ...]]
) -> list[tuple[object, ...]]:
    """Update the matching prefix in place and return the rows left to insert."""
    existing = connection.execute(
        f"SELECT rowid, {SYMBOL_COLUMNS} FROM symbols WHERE file_id = ? ORDER BY rowid",
        (file_id,),
    )
    updates: list[tuple[object, ...]] = []
    retained = 0
    for old, new in zip_longest(existing, rows):
        # The five fields between container_id and source are safe to update in place.
        if old is None or new is None or old[1:10] != new[:9] or old[15:] != new[14:]:
            existing.close()
            if old is not None:
                connection.execute(
                    "DELETE FROM symbols WHERE file_id = ? AND rowid >= ?", (file_id, old[0])
                )
            break
        if old[10:15] != new[9:14]:
            updates.append((*new[9:14], old[0]))
        retained += 1
    if updates:
        connection.executemany(
            "UPDATE symbols SET start_line=?, end_line=?, start_byte=?, end_byte=?, signature=? "
            "WHERE rowid=?",
            updates,
        )
    return rows[retained:]


def _structural_tail(
    connection: sqlite3.Connection, file_id: str, rows: list[tuple[object, ...]]
) -> list[tuple[object, ...]]:
    """Retain matching structural edges before the references in file order."""
    scope = (file_id, str(RelationKind.REFERENCES))
    existing = connection.execute(
        f"SELECT rowid, {_RELATION_COLUMNS} FROM relations "
        "WHERE file_id = ? AND kind != ? ORDER BY rowid",
        scope,
    )
    for offset, (old, new) in enumerate(zip_longest(existing, rows)):
        if old is not None and old[1:] == new:
            continue
        existing.close()
        if old is not None:
            connection.execute(
                "DELETE FROM relations WHERE file_id = ? AND kind != ? AND rowid >= ?",
                (*scope, old[0]),
            )
        # Structural rows must precede uses in rowid-bounded reads. Only
        # truncation can keep uses, and only those after the retained prefix.
        if new is None and old is not None:
            connection.execute(
                "DELETE FROM relations WHERE file_id = ? AND kind = ? AND rowid < ?",
                (*scope, old[0]),
            )
        else:
            connection.execute("DELETE FROM relations WHERE file_id = ? AND kind = ?", scope)
        return rows[offset:]
    return []


def replace_symbols_for_file(
    connection: sqlite3.Connection,
    file_id: str,
    symbols: Iterable[Symbol],
    relations: Iterable[Relation] = (),
    *,
    reconcile_references: bool = False,
) -> None:
    """Replace declarations, optionally deferring references to the same transaction."""
    symbol_rows: list[tuple[object, ...]] = [
        (
            symbol.id,
            file_id,
            symbol.language,
            str(symbol.kind),
            symbol.native_kind,
            symbol.name,
            symbol.qualified_name,
            symbol.file_path,
            symbol.container_id,
            symbol.start_line,
            symbol.end_line,
            symbol.start_byte,
            symbol.end_byte,
            symbol.signature,
            symbol.source,
            str(symbol.confidence),
            symbol_handle(symbol.id),
        )
        for symbol in symbols
    ]
    relation_rows = _relation_rows(file_id, relations)
    if reconcile_references and connection.in_transaction:
        relation_rows = _structural_tail(connection, file_id, relation_rows)
        symbol_rows = _symbol_tail(connection, file_id, symbol_rows)
    else:
        connection.execute("DELETE FROM relations WHERE file_id = ?", (file_id,))
        connection.execute("DELETE FROM symbols WHERE file_id = ?", (file_id,))
    if symbol_rows:
        connection.executemany(
            f"INSERT INTO symbols ({SYMBOL_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            symbol_rows,
        )
    _insert_relation_rows(connection, relation_rows)


def _update_shifted_references(
    connection: sqlite3.Connection,
    first_rowid: int,
    existing: sqlite3.Cursor,
    rows: Sequence[tuple[object, ...]],
) -> bool:
    """Update an edited reference followed by unchanged or shifted uses in order."""
    if len(rows) < 2 or rows[0][2] != RelationKind.REFERENCES:
        return False
    moves = []
    for old, new in zip_longest(existing, islice(rows, 1, None)):
        if old is None or new is None:
            return False
        # Ignore only the ID (includes absolute byte position), line and column.
        if old[2:11] != new[1:10] or old[13:] != new[12:]:
            return False
        if old[1] != new[0] or old[11:13] != new[10:12]:
            moves.append((new[0], new[10], new[11], old[0]))

    # A duplicate or overlapping ID skips an update. The caller rewrites the
    # whole suffix in that case, including any rows already updated in place.
    first = connection.execute(
        f"UPDATE OR IGNORE relations SET ({_RELATION_COLUMNS}) = {_RELATION_PLACEHOLDERS} "
        "WHERE rowid = ?",
        (*rows[0], first_rowid),
    )
    if first.rowcount != 1:
        return False
    if not moves:
        return True
    changed = connection.executemany(
        "UPDATE OR IGNORE relations SET id = ?, start_line = ?, start_byte_col = ? WHERE rowid = ?",
        moves,
    )
    return changed.rowcount == len(moves)


def add_relations_for_file(
    connection: sqlite3.Connection,
    file_id: str,
    relations: Iterable[Relation],
) -> bool:
    """Refresh references for one file and report whether rows were rewritten."""
    relation_rows = _relation_rows(file_id, relations)
    scope = (file_id, str(RelationKind.REFERENCES))
    # Keep the identical prefix. If the remaining sites do not line up,
    # replay the tail in input order for last-write-wins on repeated IDs.
    if connection.in_transaction:
        existing = connection.execute(
            f"SELECT rowid, {_RELATION_COLUMNS} FROM relations "
            "WHERE file_id = ? AND kind = ? ORDER BY rowid",
            scope,
        )
        for offset, (old, new) in enumerate(zip_longest(existing, relation_rows)):
            if old is not None and old[1:] == new:
                continue
            relation_rows = relation_rows[offset:]
            if old is not None and _update_shifted_references(
                connection, old[0], existing, relation_rows
            ):
                return True
            existing.close()
            if old is not None:
                connection.execute(
                    "DELETE FROM relations WHERE file_id = ? AND kind = ? AND rowid >= ?",
                    (*scope, old[0]),
                )
            break
        else:
            return False
    else:
        connection.execute("DELETE FROM relations WHERE file_id = ? AND kind = ?", scope)
    _insert_relation_rows(connection, relation_rows)
    return True


def remove_files(connection: sqlite3.Connection, file_paths: Iterable[str]) -> int:
    """Remove tracked files and all derived rows by relative path."""
    paths = list(file_paths)
    if not paths:
        return 0
    placeholders = ", ".join("?" for _ in paths)
    cursor = connection.execute(f"DELETE FROM files WHERE path IN ({placeholders})", paths)
    return cursor.rowcount
