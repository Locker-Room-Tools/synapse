"""Workspace indexing orchestration."""

import sqlite3
import warnings
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from synapse.core.index import (
    ReadProjections,
    SymbolIndex,
    index_maintenance_reason,
    install_relation_index,
    load_repo_map,
    refresh_repo_map,
)
from synapse.core.index.schema import (
    atomic_replace_database,
    cleanup_database_files,
    create_secondary_indexes,
    temporary_database_path,
)
from synapse.core.indexing.crawler import hash_source, iter_source_files
from synapse.core.indexing.parser import (
    FileScope,
    ParsedSource,
    RawReference,
    build_relations,
    parse_source,
)
from synapse.core.indexing.python_imports import PythonImportBatch
from synapse.core.indexing.references import (
    REFERENCE_FINGERPRINT_KEY,
    binding_keys,
    reconcile_affected_references,
    reference_extraction_fingerprint,
    reference_index_is_stale,
    symbol_names,
)
from synapse.core.languages import detect_language
from synapse.core.models import SourceFile
from synapse.core.workspace import db_file_path, db_path, require_workspace_path, write_metadata


@dataclass(frozen=True, slots=True)
class IndexStats:
    """Summary returned after indexing a workspace."""

    workspace_path: str
    indexed_files: int
    skipped_files: int
    removed_files: int
    failed_files: int
    total_files: int
    total_symbols: int
    languages: list[str]


def _utc_now() -> str:
    return datetime.now(tz=UTC).isoformat()


def index_source_file(
    index: SymbolIndex,
    connection: sqlite3.Connection,
    *,
    workspace_root: Path,
    relative_path: str,
    absolute_path: Path,
    language: str,
    source_bytes: bytes,
    content_hash: str,
    indexed_at: str,
    python_imports: PythonImportBatch,
) -> ParsedSource:
    """Parse one source file and upsert its file row, symbols, and relations."""
    parsed_source = parse_source(
        absolute_path,
        language,
        source_bytes,
        workspace_root=workspace_root,
    )
    index.upsert_file(
        SourceFile(
            id=relative_path,
            path=relative_path,
            language=language,
            project_root=str(workspace_root),
            content_hash=content_hash,
            indexed_at=indexed_at,
        ),
        connection=connection,
    )
    index.replace_symbols_for_file(
        relative_path,
        parsed_source.symbols,
        build_relations(parsed_source.symbols),
        connection=connection,
    )
    if language == "python":
        python_imports.record(
            relative_path, source_bytes if absolute_path.resolve() == absolute_path else None
        )
    return parsed_source


def index_workspace(workspace_path: str | Path = ".", *, force: bool = False) -> IndexStats:
    """Index or re-index a workspace into the local SQLite cache."""
    root = require_workspace_path(workspace_path)
    # A stale reference fingerprint means persisted relations were produced by older
    # extraction semantics; incremental hashing would silently keep them forever.
    force = force or reference_index_is_stale(root)
    database = db_file_path(root)
    if force or index_maintenance_reason(database) == "missing-relation-index":
        # Deferred: watch imports this package, so a module-level import would cycle.
        from synapse.core.watch.supervisor import WatchAlreadyRunning, WatchLock

        if force:
            with WatchLock(root):
                return _index_workspace(root, force=True)
        try:
            with WatchLock(root):
                install_relation_index(database)
        except WatchAlreadyRunning:
            from synapse.core.watch.daemon import ensure_watch_daemon, watch_is_running

            if not watch_is_running(root):
                raise
            ensure_watch_daemon(root)
    return _index_workspace(root, force=False)


def _index_workspace(root: Path, *, force: bool) -> IndexStats:
    target_db_path = db_path(root)
    temporary_db_path = temporary_database_path(target_db_path) if force else None
    active_db_path = temporary_db_path or target_db_path
    seen_paths: set[str] = set()
    raw_references_by_file: dict[str, list[RawReference]] = {}
    scopes_by_file: dict[str, FileScope] = {}
    affected_names: set[str] = set()
    bindings_changed = force
    indexed_files = 0
    skipped_files = 0
    failed_files = 0

    try:
        index = SymbolIndex(active_db_path, defer_secondary_indexes=temporary_db_path is not None)
        with index.transaction() as connection:
            python_imports = PythonImportBatch(index, connection)
            existing_files = (
                {}
                if force
                else {
                    source_file.path: source_file
                    for source_file in index.list_indexed_files(connection=connection)
                }
            )
            for source_path in iter_source_files(root):
                language = detect_language(source_path)
                if language is None:
                    continue
                relative_path = source_path.relative_to(root).as_posix()
                try:
                    source_bytes = source_path.read_bytes()
                    content_hash = hash_source(source_bytes)
                    existing = existing_files.get(relative_path)
                    if not force and existing is not None and existing.content_hash == content_hash:
                        seen_paths.add(relative_path)
                        skipped_files += 1
                        continue
                    old_symbols = []
                    if existing is not None:
                        old_symbols = index.list_symbols_for_file(
                            relative_path, connection=connection
                        )
                        affected_names.update(symbol_names(old_symbols))
                    parsed_source = index_source_file(
                        index,
                        connection,
                        workspace_root=root,
                        relative_path=relative_path,
                        absolute_path=source_path,
                        language=language,
                        source_bytes=source_bytes,
                        content_hash=content_hash,
                        indexed_at=_utc_now(),
                        python_imports=python_imports,
                    )
                except OSError as exc:
                    warnings.warn(
                        f"Skipping unreadable file {relative_path}: {exc}",
                        stacklevel=2,
                    )
                    failed_files += 1
                    continue

                seen_paths.add(relative_path)
                raw_references_by_file[relative_path] = parsed_source.references
                scopes_by_file[relative_path] = parsed_source.scope
                if not bindings_changed:
                    bindings_changed = binding_keys(old_symbols) != binding_keys(
                        parsed_source.symbols
                    )
                affected_names.update(symbol_names(parsed_source.symbols))
                indexed_files += 1

            removed_paths = sorted(set(existing_files) - seen_paths)
            for removed_path in removed_paths:
                affected_names.update(
                    symbol_names(
                        index.list_symbols_for_file(
                            removed_path,
                            connection=connection,
                        )
                    )
                )
            python_imports.remove(removed_paths)
            removed_files = (
                0
                if force
                else index.remove_files(
                    removed_paths,
                    connection=connection,
                )
            )
            reconcile_affected_references(
                root,
                index,
                connection,
                affected_names=affected_names if bindings_changed or removed_paths else (),
                raw_references_by_file=raw_references_by_file,
                scopes_by_file=scopes_by_file,
                removed_paths=removed_paths,
                python_imports=python_imports,
            )
            index.set_meta(
                REFERENCE_FINGERPRINT_KEY,
                reference_extraction_fingerprint(),
                connection=connection,
            )
            if temporary_db_path is not None:
                create_secondary_indexes(connection)
            if (
                force
                or indexed_files
                or removed_files
                or load_repo_map(ReadProjections(connection)) is None
            ):
                refresh_repo_map(connection)
            current_files = index.list_indexed_files(connection=connection)
            languages = sorted({source_file.language for source_file in current_files})
            workspace_stats = index.workspace_stats(connection=connection)
            total_files = workspace_stats["files"]
            total_symbols = workspace_stats["symbols"]
            assert isinstance(total_files, int)
            assert isinstance(total_symbols, int)

        if temporary_db_path is not None:
            atomic_replace_database(temporary_db_path, target_db_path)

        write_metadata(root, last_indexed_at=_utc_now(), languages=languages)
        return IndexStats(
            workspace_path=str(root),
            indexed_files=indexed_files,
            skipped_files=skipped_files,
            removed_files=removed_files,
            failed_files=failed_files,
            total_files=total_files,
            total_symbols=total_symbols,
            languages=languages,
        )
    except Exception:
        if temporary_db_path is not None:
            cleanup_database_files(temporary_db_path)
        raise


def index_workspace_payload(
    workspace_path: str | Path = ".",
    *,
    force: bool = False,
) -> dict[str, object]:
    """Return a JSON-serializable index summary."""
    return asdict(index_workspace(workspace_path, force=force))
