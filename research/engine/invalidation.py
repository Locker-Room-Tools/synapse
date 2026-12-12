"""Replay TypeScript watch edits and compare each state with a clean build."""

import argparse
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from time import process_time
from unittest.mock import patch

from research.engine.worktree_seed import verify
from synapse.core.indexing import ParsedSource, index_workspace, parse_source, references
from synapse.core.watch import WatchWorker
from synapse.core.workspace import db_path


def _build(root: Path) -> dict[str, str]:
    start = process_time()
    stats = index_workspace(root, force=True)
    cpu = process_time() - start
    assert not stats.failed_files
    database = db_path(root)
    with closing(sqlite3.connect(database)) as conn:
        facts = conn.execute("SELECT COUNT(*) FROM python_import_facts").fetchone()[0]
    print(
        json.dumps(
            dict(build_cpu=cpu, files=stats.total_files, size=database.stat().st_size, facts=facts)
        ),
        flush=True,
    )
    return verify(root)


def _edit(root: Path, path: str, expected: dict[str, str], case: str, revert: bool) -> None:
    seen: list[Path] = []

    def counted(
        path: Path, language: str, source_bytes: bytes, workspace_root: Path | None = None
    ) -> ParsedSource:
        seen.append(path)
        return parse_source(path, language, source_bytes, workspace_root)

    worker = WatchWorker(root)
    with patch.object(references, "parse_source", counted):
        start = process_time()
        stats = worker.apply_batch(reindex_paths=[path], remove_paths=[])
        cpu = process_time() - start
    assert stats.indexed_files == 1 and not stats.failed_files
    actual = verify(root)
    assert actual == expected, (case, revert, [k for k in expected if actual[k] != expected[k]])
    print(
        json.dumps(
            dict(
                case=case,
                revert=revert,
                cpu=cpu,
                parses=len(seen),
                distinct=len(set(seen)),
                **actual,
            )
        ),
        flush=True,
    )


def benchmark(snapshot: Path, rounds: int) -> None:
    if rounds < 1 or any(p.is_symlink() for p in snapshot.rglob("*")):
        raise ValueError("Provide a regular-file snapshot and a positive round count")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        root = shutil.copytree(snapshot, base / "source", ignore=shutil.ignore_patterns(".git"))
        (root / ".git").mkdir()
        path = "browser/ui/list/rangeMap.ts"
        original = (root / path).read_bytes()
        cases = [
            ("newline", path, original + b"\n"),
            ("body", path, original.replace(b"start + much", b"start - much", 1)),
            ("unexport", path, original.replace(b"export function shift", b"function shift", 1)),
            ("arrays", "common/arrays.ts", (root / "common/arrays.ts").read_bytes() + b"\n"),
        ]
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "watch"),
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WORKTREE_REUSE="1",
        ):
            initial = _build(root)
            for case, relative, changed in cases:
                file = root / relative
                before = file.read_bytes()
                assert changed != before
                file.write_bytes(changed)
                with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "control")):
                    expected = _build(root)
                for _ in range(rounds):
                    file.write_bytes(changed)
                    _edit(root, relative, expected, case, False)
                    file.write_bytes(before)
                    _edit(root, relative, initial, case, True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="VS Code src/vs/base")
    parser.add_argument("--rounds", type=int, default=2)
    args = parser.parse_args()
    benchmark(args.snapshot, args.rounds)
