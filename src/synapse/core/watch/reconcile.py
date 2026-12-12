"""Workspace reconciliation sweeps for watch mode."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from synapse.core.index import SymbolIndex
from synapse.core.indexing.branches import IdleBranch, try_branch_switch
from synapse.core.indexing.crawler import hash_source, iter_source_files
from synapse.core.watch.debounce import WatchBatch
from synapse.core.watch.worker import WatchWorker
from synapse.core.workspace import db_path, require_workspace_path


@dataclass(frozen=True, slots=True)
class ReconcileResult:
    """Summary returned after a watch reconciliation sweep."""

    workspace_path: str
    indexed_files: int
    skipped_files: int
    removed_files: int
    total_files: int
    total_symbols: int
    languages: list[str]


def build_reconcile_batch(
    workspace_path: str | Path,
) -> tuple[WatchBatch, int, dict[str, tuple[bytes, str]]]:
    """Crawl the workspace and return changed/deleted paths plus skipped count."""
    root = require_workspace_path(workspace_path)
    index = SymbolIndex(db_path(root))
    existing_files = {source_file.path: source_file for source_file in index.list_indexed_files()}
    seen_paths: set[str] = set()
    reindex_paths: list[str] = []
    prepared_sources: dict[str, tuple[bytes, str]] = {}
    skipped_files = 0

    for source_path in iter_source_files(root):
        relative_path = source_path.relative_to(root).as_posix()
        seen_paths.add(relative_path)
        source_bytes = source_path.read_bytes()
        content_hash = hash_source(source_bytes)
        existing = existing_files.get(relative_path)
        if existing is not None and existing.content_hash == content_hash:
            skipped_files += 1
            continue
        reindex_paths.append(relative_path)
        prepared_sources[relative_path] = (source_bytes, content_hash)

    remove_paths = sorted(set(existing_files) - seen_paths)
    return (
        WatchBatch(reindex_paths=sorted(reindex_paths), remove_paths=remove_paths),
        skipped_files,
        prepared_sources,
    )


def reconcile_workspace(workspace_path: str | Path) -> ReconcileResult:
    """Apply an incremental filesystem-vs-index reconciliation sweep."""
    root = require_workspace_path(workspace_path)
    return _apply_sweep(root, *build_reconcile_batch(root))


def _worth_snapshot(root: Path, batch: WatchBatch, prepared: dict[str, tuple[bytes, str]]) -> bool:
    count = len(batch.remove_paths) + len(batch.reindex_paths)
    if count < 8 and not (batch.remove_paths and batch.reindex_paths):
        return False
    if count >= 16 or sum(len(data) for data, _ in prepared.values()) >= 4096:
        return True
    # Tiny moves can still invalidate callers anywhere in the graph.
    paths = json.dumps([*batch.remove_paths, *batch.reindex_paths])
    try:
        with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as reader:
            match = reader.execute(
                """
                SELECT 1 FROM symbols s
                WHERE s.file_id IN (SELECT value FROM json_each(?))
                AND EXISTS (
                    SELECT 1 FROM relations r
                    WHERE r.to_name IN (s.name, s.qualified_name) AND r.file_id != s.file_id
                ) LIMIT 1
                """,
                (paths,),
            ).fetchone()
            return match is not None
    except sqlite3.Error:
        return False


def reconcile_branch_change(root: Path, previous: str | IdleBranch, current: str) -> bool:
    """Return whether a snapshot supplied the sweep. Small edits use the first scan."""
    if isinstance(previous, IdleBranch) and previous.matches(current):
        reconcile_workspace(root)
        return False
    batch, skipped, prepared = build_reconcile_batch(root)
    if _worth_snapshot(root, batch, prepared):
        del prepared
        if try_branch_switch(root, previous, current):
            return True
        # The checkout may have changed during an unsuccessful restoration.
        reconcile_workspace(root)
    else:
        _apply_sweep(root, batch, skipped, prepared)
    return False


def _apply_sweep(
    root: Path,
    batch: WatchBatch,
    skipped_files: int,
    prepared_sources: dict[str, tuple[bytes, str]],
) -> ReconcileResult:
    batch_result = WatchWorker(root).apply_batch(
        reindex_paths=batch.reindex_paths,
        remove_paths=batch.remove_paths,
        prepared_sources=prepared_sources,
    )
    index = SymbolIndex(db_path(root))
    current_files = index.list_indexed_files()
    languages = sorted({source_file.language for source_file in current_files})
    stats = index.workspace_stats()
    total_files = stats["files"]
    total_symbols = stats["symbols"]
    assert isinstance(total_files, int)
    assert isinstance(total_symbols, int)
    return ReconcileResult(
        workspace_path=str(root),
        indexed_files=batch_result.indexed_files,
        skipped_files=skipped_files + batch_result.skipped_files,
        removed_files=batch_result.removed_files,
        total_files=total_files,
        total_symbols=total_symbols,
        languages=languages,
    )
