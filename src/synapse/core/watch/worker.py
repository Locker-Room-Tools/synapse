"""Single-writer incremental index worker for watch batches."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from synapse.core.index import (
    PENDING_REFRESH_KEY,
    MapBridge,
    ReadProjections,
    SymbolIndex,
    load_repo_map,
    refresh_isolated_file_map,
    refresh_repo_map,
)
from synapse.core.indexing import (
    FileScope,
    PythonImportBatch,
    RawReference,
    changed_binding_names,
    hash_source,
    index_source_file,
    prepare_seed_stamp,
    publish_seed_stamp,
    reconcile_affected_references,
    symbol_names,
)
from synapse.core.languages import detect_language
from synapse.core.models import Symbol
from synapse.core.watch.state import append_journal_complete, append_journal_intent, utc_now
from synapse.core.workspace import db_path, require_workspace_path, write_metadata


@dataclass(frozen=True, slots=True)
class WatchBatchResult:
    """Summary of one applied watch batch."""

    indexed_files: int
    skipped_files: int
    removed_files: int
    failed_files: int
    affected_names: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class WatchWorker:
    """Apply file-grained watch batches through one SQLite writer."""

    def __init__(self, workspace_path: str | Path) -> None:
        self.root = require_workspace_path(workspace_path)
        self.index = SymbolIndex(db_path(self.root))

    def apply_batch(
        self,
        *,
        reindex_paths: Iterable[str],
        remove_paths: Iterable[str],
        batch_id: str | None = None,
        refresh_id: str | None = None,
        prepared_sources: Mapping[str, tuple[bytes, str]] | None = None,
    ) -> WatchBatchResult:
        """Apply reindex/remove work inside one transaction."""
        reindex = sorted(set(reindex_paths))
        remove = sorted(set(remove_paths) - set(reindex))
        if not reindex and not remove:
            return WatchBatchResult(0, 0, 0, 0)

        actual_batch_id = batch_id or uuid4().hex
        append_journal_intent(
            self.root,
            batch_id=actual_batch_id,
            reindex_paths=reindex,
            remove_paths=remove,
        )
        result = self._apply_transaction(
            reindex_paths=reindex,
            remove_paths=remove,
            prepared_sources=prepared_sources or {},
            refresh_id=refresh_id,
        )
        append_journal_complete(self.root, batch_id=actual_batch_id)
        return result

    def _apply_transaction(
        self,
        *,
        reindex_paths: list[str],
        remove_paths: list[str],
        prepared_sources: Mapping[str, tuple[bytes, str]],
        refresh_id: str | None,
    ) -> WatchBatchResult:
        indexed_files = 0
        skipped_files = 0
        removed_files = 0
        raw_references_by_file: dict[str, list[RawReference]] = {}
        scopes_by_file: dict[str, FileScope] = {}
        affected_names: set[str] = set()

        with self.index.transaction() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if refresh_id is not None:
                # A rollback restores the marker along with the prior relations.
                cleared = connection.execute(
                    "DELETE FROM index_meta WHERE key=? AND value=?",
                    (PENDING_REFRESH_KEY, refresh_id),
                )
                if not cleared.rowcount:
                    raise RuntimeError("Superseded watch sweep")
            python_imports = PythonImportBatch(self.index, connection)
            reads = ReadProjections(connection)
            previous_hashes = reads.content_hashes_by_path(reindex_paths)
            # Bound retained snapshots. Only a single addition can reuse the map.
            prior_graphs = (
                {path: reads.map_file_graph(path) for path in reindex_paths}
                if not remove_paths
                and len(reindex_paths) <= 16
                and (
                    len(reindex_paths) == 1
                    or all(path in previous_hashes for path in reindex_paths)
                )
                else None
            )
            old_symbols = {
                path: self.index.list_symbols_for_file(path, connection=connection)
                for path in set(remove_paths) | set(reindex_paths)
            }
            for path in remove_paths:
                affected_names.update(symbol_names(old_symbols[path]))

            removed_paths = set(remove_paths)
            python_imports.remove(remove_paths)
            removed_files += self.index.remove_files(remove_paths, connection=connection)
            for rel_path in reindex_paths:
                batch_update = self._reindex_file(
                    rel_path,
                    previous_hashes.get(rel_path),
                    connection=connection,
                    prepared_source=prepared_sources.get(rel_path),
                    python_imports=python_imports,
                )
                indexed_files += batch_update.indexed_files
                skipped_files += batch_update.skipped_files
                removed_files += batch_update.removed_files
                if batch_update.symbols is not None:
                    affected_names.update(
                        changed_binding_names(old_symbols[rel_path], batch_update.symbols)
                    )
                elif batch_update.removed_files:
                    removed_paths.add(rel_path)
                    affected_names.update(symbol_names(old_symbols[rel_path]))
                if batch_update.raw_references is not None:
                    raw_references_by_file[rel_path] = batch_update.raw_references
                if batch_update.scope is not None:
                    scopes_by_file[rel_path] = batch_update.scope

            touched = set(removed_paths)
            current_files = reads.batch_files(eager=prior_graphs is None)
            dependents_changed = reconcile_affected_references(
                self.root,
                self.index,
                connection,
                current_files=current_files,
                # A changed receiver or alias can affect an unchanged declared name.
                affected_names=affected_names,
                previous_symbols=old_symbols,
                touched=touched,
                raw_references_by_file=raw_references_by_file,
                scopes_by_file=scopes_by_file,
                removed_paths=removed_paths,
                python_imports=python_imports,
            )
            if (
                prior_graphs is None
                or removed_files
                or dependents_changed
                or (previous := load_repo_map(reads)) is None
            ):
                refresh_repo_map(connection, indexed_paths=current_files)
            else:
                changed = False
                bridges: tuple[MapBridge, ...] | None = previous.bridges
                for path in raw_references_by_file:
                    before, after = prior_graphs[path], reads.map_file_graph(path)
                    if path in previous_hashes and before == after:
                        continue
                    if len(prior_graphs) == 1 and refresh_isolated_file_map(
                        reads,
                        previous,
                        path,
                        before,
                        after,
                        current_files if path in previous_hashes else current_files.keys() - {path},
                    ):
                        continue
                    changed = True
                    if path not in previous_hashes or not reads.bridge_inputs_unchanged(
                        path, before, after, edited=prior_graphs
                    ):
                        bridges = None
                        break
                if changed:
                    refresh_repo_map(
                        connection, indexed_paths=current_files, unchanged_bridges=bridges
                    )

            languages = current_files.languages()
            pending = prepare_seed_stamp(self.root, connection, touched, languages)
        publish_seed_stamp(self.root, pending)
        write_metadata(self.root, last_indexed_at=utc_now(), languages=languages)
        return WatchBatchResult(
            indexed_files=indexed_files,
            skipped_files=skipped_files,
            removed_files=removed_files,
            failed_files=0,
            affected_names=sorted(affected_names),
        )

    def _reindex_file(
        self,
        rel_path: str,
        previous_hash: str | None,
        *,
        connection: sqlite3.Connection,
        prepared_source: tuple[bytes, str] | None,
        python_imports: PythonImportBatch,
    ) -> _FileUpdate:
        absolute_path = self.root / rel_path
        if not absolute_path.exists() or not absolute_path.is_file():
            python_imports.remove([rel_path])
            removed = self.index.remove_files([rel_path], connection=connection)
            return _FileUpdate(0, 0, removed, None, None)

        language = detect_language(absolute_path)
        if language is None:
            removed = self.index.remove_files([rel_path], connection=connection)
            return _FileUpdate(0, 0, removed, None, None)

        if prepared_source is None:
            source_bytes = absolute_path.read_bytes()
            content_hash = hash_source(source_bytes)
        else:
            source_bytes, content_hash = prepared_source
        if previous_hash == content_hash:
            return _FileUpdate(0, 1, 0, None, None)

        parsed_source = index_source_file(
            self.index,
            connection,
            workspace_root=self.root,
            relative_path=rel_path,
            absolute_path=absolute_path,
            language=language,
            source_bytes=source_bytes,
            content_hash=content_hash,
            indexed_at=utc_now(),
            python_imports=python_imports,
            reconcile_references=previous_hash is not None,
        )
        return _FileUpdate(
            1,
            0,
            0,
            parsed_source.symbols,
            parsed_source.references,
            parsed_source.scope,
        )


@dataclass(frozen=True, slots=True)
class _FileUpdate:
    indexed_files: int
    skipped_files: int
    removed_files: int
    symbols: list[Symbol] | None
    raw_references: list[RawReference] | None
    scope: FileScope | None = None
