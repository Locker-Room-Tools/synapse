"""SQLite schema, connection lifecycle, and database replacement."""

import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic, sleep

from synapse.core.index.contract import SCHEMA_VERSION
from synapse.core.index.handles import handle_check_sql
from synapse.core.index.integrity import repair_symbol_handles

__all__ = [
    "RESOLUTION_EXCEPTION_PREDICATE",
    "SCHEMA",
    "SCHEMA_VERSION",
    "SYMBOL_COLUMNS",
    "atomic_replace_database",
    "cleanup_database_files",
    "connection_scope",
    "create_connection",
    "create_secondary_indexes",
    "initialize_schema",
    "install_relation_index",
    "prepare_database_for_replacement",
    "temporary_database_path",
    "transaction_scope",
]

# Single source of truth for the symbols table: `SCHEMA` and the constraint migration
# must never drift. `handle` is NOT NULL and format-checked so the file itself rejects a
# writer that does not implement the current persistence contract, including an older
# daemon holding an open connection. The CHECK proves the format only; that a handle is
# the digest of its own symbol id is established by the write path and by migration.
SYMBOLS_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS symbols (
    id TEXT PRIMARY KEY,
    file_id TEXT NOT NULL,
    language TEXT NOT NULL,
    kind TEXT NOT NULL,
    native_kind TEXT NOT NULL,
    name TEXT NOT NULL,
    qualified_name TEXT,
    file_path TEXT NOT NULL,
    container_id TEXT,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    start_byte INTEGER NOT NULL,
    end_byte INTEGER NOT NULL,
    signature TEXT,
    source TEXT NOT NULL,
    confidence TEXT NOT NULL,
    handle TEXT NOT NULL CHECK ({handle_check_sql("handle")}),
    FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE CASCADE
);
"""

SYMBOLS_HANDLE_INDEX_SQL = "CREATE UNIQUE INDEX IF NOT EXISTS idx_symbols_handle ON symbols(handle)"

_RELATION_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_relations_file_id_kind ON relations(file_id, kind)"
)
_UNRESOLVED_REFERENCE_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_unresolved_references "
    "ON relations(to_name, kind, to_symbol_id, from_file_path, id) "
    "WHERE kind = 'references' AND to_symbol_id IS NULL"
)

# Keep the predicate identical in the partial index and the read query.
# Embedded NULs invalidate SQLite length-based suffix checks.
RESOLUTION_EXCEPTION_PREDICATE = """
    kind NOT IN ('import', 'namespace') AND (
        instr(name, '.') OR instr(name, char(0)) OR
        (qualified_name IS NOT NULL AND qualified_name != name AND
         (instr(qualified_name, char(0)) OR
          substr(qualified_name, -length(name)-1) != '.' || name))
    )
"""
_RESOLUTION_EXCEPTION_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_resolution_exceptions "
    f"ON symbols(kind) WHERE {RESOLUTION_EXCEPTION_PREDICATE}"
)

_EAGER_INDEX_STATEMENTS = (
    "CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name)",
    "CREATE INDEX IF NOT EXISTS idx_symbols_qualified_name ON symbols(qualified_name)",
    "CREATE INDEX IF NOT EXISTS idx_symbols_kind ON symbols(kind)",
    "CREATE INDEX IF NOT EXISTS idx_symbols_language ON symbols(language)",
    "CREATE INDEX IF NOT EXISTS idx_relations_to_symbol_id ON relations(to_symbol_id)",
    "CREATE INDEX IF NOT EXISTS idx_relations_from_symbol_id ON relations(from_symbol_id)",
    "CREATE INDEX IF NOT EXISTS idx_relations_kind ON relations(kind)",
    "CREATE INDEX IF NOT EXISTS idx_relations_to_name ON relations(to_name)",
    "CREATE INDEX IF NOT EXISTS idx_relations_from_file_path ON relations(from_file_path)",
)

_RESOLUTION_INDEX_STATEMENTS = (_UNRESOLVED_REFERENCE_INDEX_SQL, _RESOLUTION_EXCEPTION_INDEX_SQL)
_SECONDARY_INDEX_STATEMENTS = (*_EAGER_INDEX_STATEMENTS, *_RESOLUTION_INDEX_STATEMENTS)

_BASE_SCHEMA = f"""
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    language TEXT NOT NULL,
    project_root TEXT,
    content_hash TEXT NOT NULL,
    indexed_at TEXT NOT NULL
);
{SYMBOLS_TABLE_SQL}
CREATE TABLE IF NOT EXISTS relations (
    id TEXT PRIMARY KEY,
    file_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    from_symbol_id TEXT,
    to_symbol_id TEXT,
    from_file_path TEXT NOT NULL,
    to_file_path TEXT,
    to_name TEXT,
    source TEXT NOT NULL,
    confidence TEXT NOT NULL,
    start_line INTEGER,
    start_byte_col INTEGER,
    resolution TEXT,
    usage_kind TEXT,
    to_qualified_name TEXT,
    FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS python_import_facts (
    file_id TEXT NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (file_id, kind, value)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS idx_python_import_fact_lookup ON python_import_facts(kind, value)
WHERE kind IN ('dep:path', 'dep:mutated', 'mutation');

CREATE INDEX IF NOT EXISTS idx_resolution_inputs ON python_import_facts(value)
WHERE kind = 'dep:resolution';

CREATE TABLE IF NOT EXISTS index_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_symbols_file_id ON symbols(file_id);
{SYMBOLS_HANDLE_INDEX_SQL};

CREATE VIRTUAL TABLE IF NOT EXISTS symbols_fts USING fts5(
    name, qualified_name, file_path,
    content='symbols',
    content_rowid='rowid'
);
"""

_FTS_TRIGGERS = (
    """CREATE TRIGGER IF NOT EXISTS symbols_fts_after_insert AFTER INSERT ON symbols BEGIN
    INSERT INTO symbols_fts(rowid, name, qualified_name, file_path)
    VALUES (new.rowid, new.name, new.qualified_name, new.file_path);
END;""",
    """CREATE TRIGGER IF NOT EXISTS symbols_fts_after_delete AFTER DELETE ON symbols BEGIN
    INSERT INTO symbols_fts(symbols_fts, rowid, name, qualified_name, file_path)
    VALUES ('delete', old.rowid, old.name, old.qualified_name, old.file_path);
END;""",
    """CREATE TRIGGER IF NOT EXISTS symbols_fts_after_update AFTER UPDATE ON symbols
WHEN old.rowid IS NOT new.rowid OR old.name IS NOT new.name
    OR old.qualified_name IS NOT new.qualified_name OR old.file_path IS NOT new.file_path
BEGIN
    INSERT INTO symbols_fts(symbols_fts, rowid, name, qualified_name, file_path)
    VALUES ('delete', old.rowid, old.name, old.qualified_name, old.file_path);
    INSERT INTO symbols_fts(rowid, name, qualified_name, file_path)
    VALUES (new.rowid, new.name, new.qualified_name, new.file_path);
END;""",
)
SCHEMA = (
    _BASE_SCHEMA + "\n".join(_FTS_TRIGGERS) + "\n" + ";\n".join(_EAGER_INDEX_STATEMENTS) + ";\n"
)


def create_connection(db_path: Path) -> sqlite3.Connection:
    """Reopen by path if atomic publication prevents a reader from entering WAL."""
    deadline: float | None = None
    while True:
        try:
            return _open_connection(db_path)
        except sqlite3.OperationalError as error:
            if getattr(error, "sqlite_errorcode", None) not in (
                sqlite3.SQLITE_BUSY,
                sqlite3.SQLITE_READONLY_DBMOVED,
            ):
                raise
            if deadline is None:
                deadline = monotonic() + 5.0
            elif monotonic() >= deadline:
                raise
            sleep(0.01)


def _open_connection(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
    except Exception:
        connection.close()
        raise
    return connection


@contextmanager
def connection_scope(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Own and explicitly close one connection."""
    try:
        yield connection
    finally:
        connection.close()


@contextmanager
def transaction_scope(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Commit or roll back a connection and always close it."""
    with connection_scope(connection) as scoped_connection, scoped_connection:
        yield scoped_connection


_RELATION_COLUMN_MIGRATIONS = (
    ("start_line", "INTEGER"),
    ("start_byte_col", "INTEGER"),
    ("resolution", "TEXT"),
    ("usage_kind", "TEXT"),
    ("to_qualified_name", "TEXT"),
)


_SYMBOL_COLUMN_MIGRATIONS = (("handle", "TEXT"),)


def _migrate_columns(
    connection: sqlite3.Connection,
    table: str,
    migrations: tuple[tuple[str, str], ...],
) -> None:
    table_exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    if table_exists is None:
        return
    existing = {str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})").fetchall()}
    for column, column_type in migrations:
        if column not in existing:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}")


SYMBOL_COLUMNS = (
    "id, file_id, language, kind, native_kind, name, qualified_name, file_path, "
    "container_id, start_line, end_line, start_byte, end_byte, signature, source, "
    "confidence, handle"
)


def _table_exists(connection: sqlite3.Connection, table: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


def _rebuild_symbols_table(connection: sqlite3.Connection) -> None:
    """Recreate `symbols` so the file enforces the handle constraint.

    SQLite cannot add NOT NULL/CHECK in place. The FTS triggers are dropped first so
    they do not follow the renamed table, and the copy assigns new rowids, so the
    caller must rebuild the external-content FTS index afterwards.

    Driven by explicit statements inside one transaction: `executescript` would commit
    the partially rebuilt table. The preceding handle repair may already have opened a
    transaction, in which case the rebuild simply joins it.
    """
    owns_transaction = not connection.in_transaction
    if owns_transaction:
        connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute("DROP TRIGGER IF EXISTS symbols_fts_after_insert")
        connection.execute("DROP TRIGGER IF EXISTS symbols_fts_after_delete")
        connection.execute("DROP TRIGGER IF EXISTS symbols_fts_after_update")
        connection.execute("ALTER TABLE symbols RENAME TO symbols_migrating")
        connection.execute(SYMBOLS_TABLE_SQL)
        connection.execute(
            f"INSERT INTO symbols ({SYMBOL_COLUMNS}) SELECT {SYMBOL_COLUMNS} FROM symbols_migrating"
        )
        # Inside the rebuild, so a collision rolls the whole migration back instead of
        # surfacing later against a table that has already been committed. `SCHEMA`
        # recreates it with IF NOT EXISTS, which is then a no-op.
        connection.execute(SYMBOLS_HANDLE_INDEX_SQL)
        connection.execute("DROP TABLE symbols_migrating")
    except Exception:
        connection.rollback()
        raise
    connection.commit()


def initialize_schema(
    connection: sqlite3.Connection, *, defer_secondary_indexes: bool = False
) -> None:
    """Create or migrate the index schema on an open connection."""
    version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if defer_secondary_indexes and (
        version or connection.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
    ):
        raise ValueError("Secondary index deferral requires an empty database")
    _migrate_columns(connection, "relations", _RELATION_COLUMN_MIGRATIONS)
    _migrate_columns(connection, "symbols", _SYMBOL_COLUMN_MIGRATIONS)
    if version < 6 and _table_exists(connection, "symbols"):
        # Repair while the constraint does not exist yet, then let the file carry it.
        repair_symbol_handles(connection)
        _rebuild_symbols_table(connection)
    connection.executescript(_BASE_SCHEMA if defer_secondary_indexes else SCHEMA)
    if 6 <= version < 8:
        # IF NOT EXISTS leaves the unconditional update trigger on existing stores.
        if not connection.in_transaction:
            connection.execute("BEGIN")
        connection.execute("DROP TRIGGER IF EXISTS symbols_fts_after_update")
        for statement in _FTS_TRIGGERS:
            connection.execute(statement)
    if version < 6 and not defer_secondary_indexes:
        # The symbols-table rebuild invalidates FTS rowids.
        connection.execute("INSERT INTO symbols_fts(symbols_fts) VALUES ('rebuild')")
    if version < SCHEMA_VERSION:
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        # This transaction already holds the writer lock. Populated upgrades
        # wait for exclusive ownership of the workspace watcher.
        if not connection.execute("SELECT 1 FROM relations LIMIT 1").fetchone():
            connection.execute(_RELATION_INDEX_SQL)
            if not defer_secondary_indexes:
                for statement in _RESOLUTION_INDEX_STATEMENTS:
                    connection.execute(statement)


def create_secondary_indexes(connection: sqlite3.Connection) -> None:
    """Finish a deferred schema on the caller's write transaction."""
    # The private database starts empty. Populate external content once before
    # enabling incremental maintenance and publishing the completed index.
    connection.execute("INSERT INTO symbols_fts(symbols_fts) VALUES ('rebuild')")
    for statement in _FTS_TRIGGERS:
        connection.execute(statement)
    for statement in _SECONDARY_INDEX_STATEMENTS:
        connection.execute(statement)


def install_relation_index(database: Path) -> None:
    """Install relation access indexes while the caller owns the workspace watch lock."""
    with transaction_scope(create_connection(database)) as connection:
        connection.execute(_RELATION_INDEX_SQL)
        for statement in _RESOLUTION_INDEX_STATEMENTS:
            connection.execute(statement)


def temporary_database_path(target_db_path: Path) -> Path:
    """Create a closed same-directory path suitable for an atomic replacement."""
    target_db_path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        prefix=f".{target_db_path.stem}.",
        suffix=".tmp",
        dir=target_db_path.parent,
        delete=False,
    ) as temporary_file:
        return Path(temporary_file.name)


def _sidecar_paths(db_path: Path) -> tuple[Path, ...]:
    suffixes = ("-journal", "-shm", "-wal")
    return tuple(db_path.with_name(f"{db_path.name}{suffix}") for suffix in suffixes)


def cleanup_database_files(db_path: Path) -> None:
    """Remove a SQLite database and its sidecar files."""
    db_path.unlink(missing_ok=True)
    for sidecar_path in _sidecar_paths(db_path):
        sidecar_path.unlink(missing_ok=True)


def prepare_database_for_replacement(db_path: Path) -> None:
    """Checkpoint WAL content into the main file and close all handles."""
    with connection_scope(create_connection(db_path)) as connection:
        busy, _, _ = connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if busy:
            raise sqlite3.OperationalError("database is locked during WAL checkpoint")
        # A concurrent reader can make the journal switch fail immediately
        # without honoring SQLite's busy timeout. Retry only this transition.
        deadline = monotonic() + 1.0
        while True:
            try:
                mode = connection.execute("PRAGMA journal_mode = DELETE").fetchone()[0]
            except sqlite3.OperationalError as error:
                if (
                    getattr(error, "sqlite_errorcode", None) != sqlite3.SQLITE_BUSY
                    or monotonic() >= deadline
                ):
                    raise
                sleep(0.01)
            else:
                if mode != "delete":
                    raise sqlite3.OperationalError("failed to leave WAL mode during replacement")
                break


def atomic_replace_database(
    source_db_path: Path, target_db_path: Path, *, validate: Callable[[], None] | None = None
) -> None:
    """Publish a checkpointed database while the workspace writer lock is held."""
    prepare_database_for_replacement(source_db_path)
    if target_db_path.exists():
        prepare_database_for_replacement(target_db_path)
        if os.name == "posix":
            # A reserved lock permits readers but prevents a late WAL switch.
            # POSIX keeps the lock on the old inode until we close it.
            with connection_scope(sqlite3.connect(target_db_path)) as guard:
                guard.execute("BEGIN IMMEDIATE")
                if guard.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
                    raise sqlite3.OperationalError(
                        "journal mode changed before database replacement"
                    )
                if validate is not None:
                    validate()
                os.replace(source_db_path, target_db_path)
            return
    # Windows requires the target handles to be closed before replacement.
    if validate is not None:
        validate()
    os.replace(source_db_path, target_db_path)
