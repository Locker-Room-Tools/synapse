"""Workspace reconciliation sweeps for watch mode."""

import json
import os
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from synapse.core.index import PENDING_REFRESH_KEY, SymbolIndex
from synapse.core.indexing import hash_source, iter_source_entries
from synapse.core.indexing.branches import IdleBranch, try_branch_switch
from synapse.core.watch.debounce import WatchBatch
from synapse.core.watch.worker import WatchBatchResult, WatchWorker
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


type FileStamps = dict[str, tuple[int, int, int, int, int, str]]


def build_reconcile_batch(
    workspace_path: str | Path,
    *,
    stamps: FileStamps | None = None,
    publish: bool = False,
) -> tuple[WatchBatch, int, dict[str, tuple[bytes, str]]]:
    """Crawl the workspace and return changed/deleted paths plus skipped count."""
    root = require_workspace_path(workspace_path)
    index = SymbolIndex(db_path(root))
    with index.read_session() as reads:
        existing_files = reads.all_content_hashes()
        prior = reads.get_meta(PENDING_REFRESH_KEY) if publish else None
    refresh_id: str | None = None

    def detected() -> None:
        nonlocal refresh_id
        if publish and refresh_id is None:
            refresh_id = uuid4().hex
            index.set_meta(PENDING_REFRESH_KEY, refresh_id)

    seen_paths: set[str] = set()
    reindex_paths: list[str] = []
    prepared_sources: dict[str, tuple[bytes, str]] = {}
    skipped_files = 0

    for source_path, relative_path, _ in iter_source_entries(root):
        seen_paths.add(relative_path)
        existing_hash = existing_files.get(relative_path)
        try:
            if stamps is not None:
                info = source_path.stat()
                stamp = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
                if existing_hash and stamps.get(relative_path) == (*stamp, existing_hash):
                    skipped_files += 1
                    continue
            source_bytes = source_path.read_bytes()
        except (FileNotFoundError, NotADirectoryError):
            # A generator can remove a file between enumeration and reading.
            if not root.is_dir():
                raise
            seen_paths.discard(relative_path)
            continue
        content_hash = hash_source(source_bytes)
        if stamps is not None:
            stamps[relative_path] = (*stamp, content_hash)
        if existing_hash == content_hash:
            skipped_files += 1
            continue
        detected()
        reindex_paths.append(relative_path)
        prepared_sources[relative_path] = (source_bytes, content_hash)

    if stamps is not None:
        for missing in stamps.keys() - seen_paths:
            del stamps[missing]
    remove_paths = sorted(set(existing_files) - seen_paths)
    if remove_paths:
        detected()
    if prior and not refresh_id:
        # A failed sweep may have been reverted while the watcher was stopped.
        with index.transaction() as connection:
            connection.execute(
                "DELETE FROM index_meta WHERE key=? AND value=?", (PENDING_REFRESH_KEY, prior)
            )
    return (
        WatchBatch(
            reindex_paths=sorted(reindex_paths), remove_paths=remove_paths, refresh_id=refresh_id
        ),
        skipped_files,
        prepared_sources,
    )


def reconcile_workspace(workspace_path: str | Path) -> ReconcileResult:
    """Apply an incremental filesystem-vs-index reconciliation sweep."""
    root = require_workspace_path(workspace_path)
    return _apply_sweep(root, *build_reconcile_batch(root, publish=True))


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
    batch, skipped, prepared = build_reconcile_batch(root, publish=True)
    if _worth_snapshot(root, batch, prepared):
        del prepared
        if try_branch_switch(root, previous, current):
            return True
        # The checkout may have changed during an unsuccessful restoration.
        reconcile_workspace(root)
    else:
        _apply_sweep(root, batch, skipped, prepared)
    return False


class PollingSweep:
    """One watcher's transient hints. Every poll still checks membership and indexed hashes."""

    def __init__(self, full_interval_s: int) -> None:
        self.full_interval_s = full_interval_s
        self.deadline = 0.0
        # Windows ctime records creation, not edits with a restored mtime.
        self.stamps: FileStamps | None = {} if os.name == "posix" else None

    def poll(self, root: Path) -> bool:
        """Run one sweep and report whether it required index changes."""
        now = time.monotonic()
        if self.stamps is not None and now >= self.deadline:
            self.stamps.clear()
            self.deadline = now + self.full_interval_s
        batch, _, prepared = build_reconcile_batch(root, stamps=self.stamps, publish=True)
        if batch.reindex_paths or batch.remove_paths:
            _apply_batch(root, batch, prepared)
            return True
        return False


def _apply_batch(
    root: Path, batch: WatchBatch, prepared_sources: dict[str, tuple[bytes, str]]
) -> WatchBatchResult:
    return WatchWorker(root).apply_batch(
        reindex_paths=batch.reindex_paths,
        remove_paths=batch.remove_paths,
        prepared_sources=prepared_sources,
        refresh_id=batch.refresh_id,
    )


def _apply_sweep(
    root: Path,
    batch: WatchBatch,
    skipped_files: int,
    prepared_sources: dict[str, tuple[bytes, str]],
) -> ReconcileResult:
    batch_result = _apply_batch(root, batch, prepared_sources)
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
