"""Time backup + incremental indexing in disposable, linked Git worktrees."""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from research.engine.cold10 import input_digest
from research.engine.cycle5 import graph
from research.engine.incremental import map_digest
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path, read_metadata, workspace_id


def seed(source: Path, target: Path) -> None:
    """Copy only SQLite state from our own same-build donor to a private, empty cache."""
    destination = db_path(target)
    destination.touch(exist_ok=False)
    with (
        closing(sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)) as donor,
        closing(sqlite3.connect(destination)) as copy,
    ):
        donor.backup(copy)
        with copy:
            copy.execute("UPDATE files SET project_root = ?", (str(target.resolve()),))


def verify(root: Path) -> dict[str, str]:
    metadata = read_metadata(root)
    assert metadata and metadata.path == str(root.resolve())
    assert metadata.workspace_id == workspace_id(root)
    database = db_path(root)
    with closing(sqlite3.connect(database)) as conn:
        assert conn.execute("SELECT DISTINCT project_root FROM files").fetchall() == [
            (metadata.path,)
        ]
        assert conn.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        conn.execute("INSERT INTO symbols_fts(symbols_fts, rank) VALUES('integrity-check', 1)")
        facts = conn.execute("SELECT * FROM python_import_facts ORDER BY 1,2,3").fetchall()
        # Rowids differ after incremental edits. Compare stable identities and scores.
        searches = [
            conn.execute(
                "SELECT s.id, f.rank FROM symbols_fts AS f JOIN symbols AS s ON s.rowid=f.rowid "
                "WHERE symbols_fts MATCH ? ORDER BY f.rank, s.id LIMIT 100",
                (query,),
            ).fetchall()
            for query in ("test*", "index*", "get*", "seedprobe", "client*", "spawn*")
        ]
    return {
        "inputs": input_digest(database),
        "graph": graph(database),
        "map": map_digest(database),
        "imports": hashlib.sha256(repr(facts).encode()).hexdigest(),
        "fts": hashlib.sha256(repr(searches).encode()).hexdigest(),
    }


def git(repo: Path, *args: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    subprocess.run(
        ["git", "-c", "user.name=Research", "-c", "user.email=local@example.invalid", *args],
        cwd=repo,
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
    )


def change_branch(source: Path, target: Path) -> None:
    with closing(sqlite3.connect(db_path(source))) as conn:
        paths = conn.execute(
            "SELECT s.file_path FROM symbols s LEFT JOIN relations r ON r.to_symbol_id=s.id "
            "GROUP BY s.file_path ORDER BY sum(r.from_file_path != s.file_path) DESC, "
            "count(r.id) DESC, s.file_path LIMIT 2"
        ).fetchall()
    moved, edited = (target / path for (path,) in paths)
    addition = {
        ".py": b"\n\ndef seedprobe() -> int:\n    return 23\n",
        ".go": b"\nfunc seedprobe() int { return 23 }\n",
        ".rs": b"\nfn seedprobe() -> usize { 23 }\n",
        ".cs": b"\ninternal class Seedprobe {}\n",
        ".ts": b"\nexport function seedprobe(): number { return 23 }\n",
    }[edited.suffix]
    new = moved.with_name("seedprobe_moved" + moved.suffix)
    assert not new.exists()
    moved.rename(new)
    with edited.open("ab") as stream:
        stream.write(addition)
    git(target, "add", "-f", "-A")
    git(target, "commit", "-qm", "Move a source and extend another")


def compare(
    project: str, donor: Path, target: Path, files: int, changed: bool, *, production: bool
) -> None:
    expected = None
    for run, first in enumerate((False, True, True, False)):
        for reuse in (first, not first):
            with (
                tempfile.TemporaryDirectory(dir=target.parent) as data,
                patch.dict(os.environ, SYNAPSE_DATA_DIR=data),
            ):
                if production:
                    destination = Path(data) / "workspaces" / donor.parent.name
                    shutil.copytree(donor.parent, destination)
                start = perf_counter()
                if reuse and not production:
                    seed(donor, target)
                ready = perf_counter()
                stats = index_workspace(target, force=not reuse)
                elapsed = perf_counter() - start
                assert not stats.failed_files and stats.total_files == files
                assert stats.removed_files == int(reuse and changed)
                assert stats.indexed_files == (2 * int(changed) if reuse else files)
                actual = verify(target)
                if expected is None:
                    expected = actual
                assert actual == expected, [k for k in actual if actual[k] != expected[k]]
                row = {
                    "project": project,
                    "changed": changed,
                    "run": run,
                    "reuse": reuse,
                    "seconds": elapsed,
                    "backup": ready - start if reuse and not production else 0,
                    "production": production,
                    "files": files,
                    "symbols": stats.total_symbols,
                    "bytes": db_path(target).stat().st_size,
                    **actual,
                }
                print(json.dumps(row), flush=True)


def benchmark(snapshot: Path, *, production: bool = False) -> None:
    if any(p.is_symlink() for p in snapshot.rglob("*")):
        raise ValueError("Use regular-file snapshots only")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        source = shutil.copytree(snapshot, base / "source", ignore=shutil.ignore_patterns(".git"))
        target = base / "target"
        git(source, "init", "-q", "--template=")
        git(source, "add", "-f", "-A")
        git(source, "commit", "-qm", "Pinned sources")
        git(source, "worktree", "add", "-qb", "candidate", str(target))
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(base / "data")):
            donor = index_workspace(source, force=True)
            assert donor.total_files and not donor.failed_files
            original = verify(source)
            for changed in (False, True):
                if changed:
                    change_branch(source, target)
                compare(
                    snapshot.name,
                    db_path(source),
                    target,
                    donor.total_files,
                    changed,
                    production=production,
                )
            assert verify(source) == original


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path, nargs="+")
    parser.add_argument("--production", action="store_true")
    args = parser.parse_args()
    for root in args.snapshots:
        benchmark(root, production=args.production)
