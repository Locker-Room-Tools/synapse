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
from synapse.core.indexing.branches import BranchSeed
from synapse.core.indexing.crawler import hash_source, iter_source_entries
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
    changed_binding_names,
    reconcile_affected_references,
    reference_extraction_fingerprint,
    reference_index_is_stale,
    symbol_names,
)
from synapse.core.indexing.seed_checksum import update_checksum
from synapse.core.indexing.worktrees import (
    certify_build,
    prepare_seed_stamp,
    publish_seed_stamp,
    seed_shared_store,
    seed_worktree,
)
from synapse.core.models import SourceFile, Symbol
from synapse.core.workspace import (
    db_file_path,
    db_path,
    record_workspace_use,
    require_workspace_path,
    write_metadata,
)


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
    reconcile_references: bool = False,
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
        reconcile_references=reconcile_references,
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
    cold = not database.exists()
    if force or cold or index_maintenance_reason(database) == "missing-relation-index":
        # Deferred: watch imports this package, so a module-level import would cycle.
        from synapse.core.watch.supervisor import WatchAlreadyRunning, WatchLock

        if force or cold:
            with WatchLock(root):
                # Another initializer may have published while we acquired ownership.
                return _index_workspace(
                    root, staged=force or not database.exists(), allow_seed=not force
                )
        try:
            with WatchLock(root):
                install_relation_index(database)
        except WatchAlreadyRunning:
            from synapse.core.watch.daemon import ensure_watch_daemon, watch_is_running

            if not watch_is_running(root):
                raise
            ensure_watch_daemon(root)
    return _index_workspace(root, staged=False)


def _index_workspace(
    root: Path, *, staged: bool, allow_seed: bool = False, branch: BranchSeed | None = None
) -> IndexStats:
    target_db_path = db_path(root)
    temporary_db_path = temporary_database_path(target_db_path) if staged else None
    active_db_path = temporary_db_path or target_db_path
    seen_paths: set[str] = set()
    raw_references_by_file: dict[str, list[RawReference]] = {}
    scopes_by_file: dict[str, FileScope] = {}
    affected_names: set[str] = set()
    previous_symbols: dict[str, list[Symbol]] = {}
    indexed_files = 0
    skipped_files = 0
    failed_files = 0

    try:
        seeded = (
            allow_seed
            and temporary_db_path is not None
            and (
                seed_shared_store(root, temporary_db_path) or seed_worktree(root, temporary_db_path)
            )
        )
        if branch is not None:
            assert temporary_db_path is not None and not allow_seed
            branch.stage(temporary_db_path, root)
            seeded = True
        rebuild = staged and not seeded
        index = SymbolIndex(active_db_path, defer_secondary_indexes=rebuild)
        with index.transaction() as connection:
            if seeded:
                connection.execute("PRAGMA secure_delete=ON")
                if branch is None:
                    connection.execute(
                        "UPDATE files SET project_root=? WHERE project_root<>?",
                        (str(root), str(root)),
                    )
            python_imports = PythonImportBatch(index, connection)
            existing_files = (
                {}
                if rebuild
                else {
                    source_file.path: source_file
                    for source_file in index.list_indexed_files(connection=connection)
                }
            )
            for source_path, relative_path, language in iter_source_entries(root):
                try:
                    source_bytes = source_path.read_bytes()
                    content_hash = hash_source(source_bytes)
                    existing = existing_files.get(relative_path)
                    if (
                        existing is not None
                        and existing.content_hash == content_hash
                        and existing.language == language
                    ):
                        seen_paths.add(relative_path)
                        skipped_files += 1
                        continue
                    old_symbols = []
                    if existing is not None:
                        old_symbols = index.list_symbols_for_file(
                            relative_path, connection=connection
                        )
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
                        reconcile_references=existing is not None,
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
                if existing_files:
                    names = changed_binding_names(old_symbols, parsed_source.symbols)
                    affected_names.update(names)
                    if names and parsed_source.scope.module is not None:
                        previous_symbols[relative_path] = [
                            s for s in old_symbols if s.name in names
                        ]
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
                if rebuild
                else index.remove_files(
                    removed_paths,
                    connection=connection,
                )
            )
            touched = set(removed_paths) if not staged or branch is not None else None
            current_files = ReadProjections(connection).indexed_files_by_path()
            reconcile_affected_references(
                root,
                index,
                connection,
                current_files=current_files,
                affected_names=affected_names,
                previous_symbols=previous_symbols,
                touched=touched,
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
            if rebuild:
                create_secondary_indexes(connection)
            elif seeded and (indexed_files or removed_files):
                # FTS delete markers retain terms until a segment merge.
                connection.execute("INSERT INTO symbols_fts(symbols_fts) VALUES ('rebuild')")
            if (
                rebuild
                or indexed_files
                or removed_files
                or load_repo_map(ReadProjections(connection)) is None
            ):
                refresh_repo_map(connection, indexed_paths=current_files)
            languages = sorted({source_file.language for source_file in current_files.values()})
            workspace_stats = index.workspace_stats(connection=connection)
            total_files = workspace_stats["files"]
            total_symbols = workspace_stats["symbols"]
            assert isinstance(total_files, int)
            assert isinstance(total_symbols, int)
            pending = None
            if branch is not None:
                if failed_files:
                    raise ValueError("Incomplete branch reconciliation")
                pending = branch.stamp_for(root, languages)
                if touched:
                    pending["logical"] = update_checksum(
                        active_db_path, connection, touched, pending["logical"]
                    )
            elif touched and not failed_files:
                pending = prepare_seed_stamp(root, connection, touched, languages)

        if temporary_db_path is not None:
            if branch is not None:
                hashes = {f.path: f.content_hash for f in current_files.values()}
                atomic_replace_database(
                    temporary_db_path,
                    target_db_path,
                    validate=lambda: branch.validate(root, hashes),
                )
            else:
                if not failed_files:
                    certify_build(root, temporary_db_path, languages)
                atomic_replace_database(temporary_db_path, target_db_path)

        publish_seed_stamp(root, pending)
        write_metadata(root, last_indexed_at=_utc_now(), languages=languages)
        if branch is None:
            record_workspace_use(root)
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
    except BaseException:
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
