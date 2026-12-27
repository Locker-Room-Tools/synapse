"""Incremental evidence for a worktree copy, independent of SQLite page layout."""

import hashlib
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path

from synapse.core.index import PENDING_REFRESH_KEY, SCHEMA_VERSION
from synapse.core.index.schema import create_secondary_indexes, initialize_schema

# Keep one term per file, including its identity, and a separate term for global metadata.
_TABLES = ("files", "symbols", "relations", "python_import_facts")
_MODULUS = 1 << 256


def _query(connection: sqlite3.Connection, table: str) -> str:
    fields = ",".join(
        '"' + row[1].replace('"', '""') + '"'
        for row in connection.execute(f"PRAGMA table_info({table})")
    )
    key = "id" if table == "files" else "file_id"
    order = "kind,value" if table == "python_import_facts" else "rowid"
    return (
        f"SELECT json_group_array(json_array({fields})) FROM "
        f"(SELECT * FROM {table} WHERE {key} = ? ORDER BY {order})"
    )


def _sum(connection: sqlite3.Connection, paths: Iterable[str] | None = None) -> int:
    """Sum SHA-256 digests modulo 2**256 so writes can subtract their old contributions."""
    queries = [_query(connection, table) for table in _TABLES]
    metadata = connection.execute(
        "SELECT json_group_array(json_array(key,value)) FROM "
        "(SELECT * FROM index_meta WHERE key<>? ORDER BY key)",
        (PENDING_REFRESH_KEY,),
    ).fetchone()[0]
    total = int.from_bytes(hashlib.sha256(metadata.encode()).digest())
    if paths is None:
        paths = (row[0] for row in connection.execute("SELECT id FROM files"))
    for path in paths:
        digest = hashlib.sha256()
        for i, query in enumerate(queries):
            rows = connection.execute(query, (path,)).fetchone()[0]
            if i == 0 and rows == "[]":
                break
            digest.update(rows.encode())
        else:
            total += int.from_bytes(digest.digest())
    return total % _MODULUS


def initial_checksum(database: Path) -> str:
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        return f"{_sum(connection):064x}"


def update_checksum(
    database: Path,
    writer: sqlite3.Connection,
    paths: set[str],
    previous: str,
) -> str:
    """Apply the delta, never replace old evidence with a measurement of untrusted state."""
    # The writer owns SQLite's write lock. A separate reader sees the last commit,
    # including committed WAL pages, while the writer sees this batch's changes.
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=0)) as reader:
        reader.execute("BEGIN")
        before = _sum(reader, paths)
    updated = (int(previous, 16) - before + _sum(writer, paths)) % _MODULUS
    return f"{updated:064x}"


def copy_verified_rows(connection: sqlite3.Connection, expected: str) -> None:
    """Import only live rows. Free pages, obsolete FTS terms and donor triggers stay behind."""
    connection.execute("PRAGMA foreign_keys=ON")
    initialize_schema(connection, defer_secondary_indexes=True)
    with connection:
        connection.execute("BEGIN")
        if connection.execute("PRAGMA donor.user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Incompatible donor schema")
        for table in _TABLES:
            order = "" if table == "python_import_facts" else " ORDER BY rowid"
            connection.execute(
                f"INSERT INTO main.{table} SELECT * FROM donor.{table} NOT INDEXED{order}"
            )
        # Watch state belongs to the live workspace, never to a seed.
        connection.execute(
            "INSERT INTO main.index_meta SELECT * FROM donor.index_meta NOT INDEXED "
            "WHERE key<>? ORDER BY rowid",
            (PENDING_REFRESH_KEY,),
        )
        if f"{_sum(connection):064x}" != expected:
            raise ValueError("Unverified incremental snapshot")
        create_secondary_indexes(connection)
