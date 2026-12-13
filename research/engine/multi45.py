"""Replay local source edits against the Synapse writer selected by PYTHONPATH."""

import argparse
import hashlib
import json
import sqlite3
import sysconfig
import tarfile
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from synapse.core.indexing import index_workspace
from synapse.core.watch.worker import WatchWorker

# Each edit changes the first occurrence in an existing function body.
EDITS = {
    "click": ("core.py", "name.startswith(incomplete)", "name.endswith(incomplete)"),
    "_pytest": ("python.py", "fail(msg, pytrace=False)", "fail(msg, pytrace=True)"),
    "gin": ("context.go", 'panic("err is nil")', 'panic("nil error")'),
    "cobra": ("command.go", "c.getOut(os.Stdout)", "c.getErr(os.Stdout)"),
    "json": ("src/de.rs", "Vec::new()", "Vec::with_capacity(8)"),
    "ripgrep": ("crates/core/flags/defs.rs", "set_after(", "set_before("),
    "Dapper": ("Dapper/SqlMapper.cs", "return true;", "return false;"),
    "MediatR": ("src/MediatR/Mediator.cs", "new ArgumentNullException(", "new ArgumentException("),
}
# Declarations with existing cross-file references in the pinned projects.
RENAMES = {
    "Dapper": (b"void PurgeQueryCache()", b"void DropQueryCache48()"),
    "_pytest": (b"def parametrize(", b"def parametrized48("),
}
APPEND = {
    ".py": "def Cycle45Probe() -> None: pass",
    ".go": "func Cycle45Probe() {}",
    ".rs": "pub fn Cycle45Probe() {}",
    ".cs": "internal class Cycle45Probe {}",
}


def prepare(archives: Path, project: str, root: Path) -> None:
    suffix = Path(EDITS[project][0]).suffix
    if suffix == ".py":
        source = Path(sysconfig.get_path("purelib")) / project
        for path in source.rglob("*.py"):
            dest = root / path.relative_to(source)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(path.read_bytes())
        return

    pins = Path(__file__).parents[1] / "benchmarks/projects.tsv"
    for line in pins.read_text().splitlines()[1:]:
        _, _, repo, commit, _ = line.split()
        if repo.split("/")[-1] != project:
            continue
        with tarfile.open(archives / (repo.replace("/", "_") + ".tgz")) as archive:
            if archive.pax_headers.get("comment") != commit:
                raise ValueError(f"{repo} archive must be at {commit}")
            for item in archive:
                if item.isfile() and item.name.endswith(suffix):
                    dest = root.joinpath(*Path(item.name).parts[1:]).resolve()
                    if not dest.is_relative_to(root):
                        raise ValueError(item.name)
                    source_file = archive.extractfile(item)
                    assert source_file is not None
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(source_file.read())
        return
    raise ValueError(project)


def snapshot(worker: WatchWorker, path: str) -> dict[str, str]:
    queries = {
        "files": "SELECT id,path,language,project_root,content_hash FROM files ORDER BY id",
        "symbols": "SELECT * FROM symbols ORDER BY file_id,rowid",
        "relations": "SELECT * FROM relations ORDER BY file_id,rowid",
        "imports": "SELECT * FROM python_import_facts ORDER BY file_id,kind,value",
        "meta": "SELECT * FROM index_meta WHERE key != 'reference_fingerprint' ORDER BY key",
        "fingerprint": "SELECT value FROM index_meta WHERE key = 'reference_fingerprint'",
        "fts": """SELECT s.id,rank FROM symbols_fts JOIN symbols s ON s.rowid=symbols_fts.rowid
                  WHERE symbols_fts MATCH ? ORDER BY rank,s.id""",
    }
    hashes = {}
    with worker.index.transaction() as db:
        assert db.execute("PRAGMA foreign_key_check").fetchone() is None
        db.execute("INSERT INTO symbols_fts(symbols_fts,rank) VALUES('integrity-check',1)")
        for name, sql in queries.items():
            args = (f'"{Path(path).name}" OR Cycle45Probe',) if name == "fts" else ()
            digest = hashlib.sha256()
            rows = db.execute(sql, args)
            for row in rows:
                values = tuple(row)
                if name == "files":
                    assert values[3] == str(worker.root)
                    values = values[:3] + values[4:]
                digest.update(repr(values).encode())
            hashes[name] = digest.hexdigest()
    return hashes


def meter(db: sqlite3.Connection) -> None:
    db.execute("CREATE TABLE edits(op TEXT)")
    for table in ("symbols", "relations"):
        for op in ("insert", "delete", "update"):
            db.execute(f"""CREATE TRIGGER count_{table}_{op} AFTER {op} ON {table}
                           BEGIN INSERT INTO edits VALUES ('{table}_{op}'); END""")


def replay(project: str, root: Path, repeat: int, *, renames: bool = False) -> None:
    path, old, new = EDITS[project]
    target = root / path
    original = target.read_bytes()
    body = original.replace(old.encode(), new.encode(), 1)
    assert original != body
    extra = body + f"\n{APPEND[target.suffix]}\n".encode()
    states = {"body": body, "add": extra, "remove": body, "restore": original}
    if renames and project in RENAMES:
        before, after = RENAMES[project]
        if original.count(before) != 1 or after in original:
            raise ValueError(f"Unexpected declaration in {path}")
        states["rename"] = original.replace(before, after, 1)
        states["back"] = original
    stats = index_workspace(root, force=True)
    assert not stats.failed_files
    worker = WatchWorker(root)
    if not repeat:
        with worker.index.transaction() as db:
            meter(db)
            print(
                json.dumps(
                    dict(
                        project=project,
                        files=stats.total_files,
                        symbols=stats.total_symbols,
                        relations=db.execute("SELECT COUNT(*) FROM relations").fetchone()[0],
                        schema=db.execute("PRAGMA user_version").fetchone()[0],
                    )
                )
            )

    for step in range(repeat + 1):
        for state, data in states.items():
            target.write_bytes(data)
            start = time.perf_counter_ns()
            cpu = time.process_time_ns()
            result = worker.apply_batch(reindex_paths=[path], remove_paths=[])
            cpu_ms = (time.process_time_ns() - cpu) / 1e6
            wall_ms = (time.perf_counter_ns() - start) / 1e6
            assert not result.failed_files and result.indexed_files == 1
            if repeat:
                if step:
                    print(json.dumps(dict(project=project, state=state, cpu=cpu_ms, wall=wall_ms)))
                continue
            with worker.index.transaction() as db:
                counts = dict(db.execute("SELECT op, count(*) FROM edits GROUP BY op"))
                db.execute("DELETE FROM edits")
            actual = snapshot(worker, path)
            with patch.dict("os.environ", SYNAPSE_DATA_DIR=str(root.parent / state)):
                rebuilt = index_workspace(root, force=True)
                assert not rebuilt.failed_files
                expected = snapshot(WatchWorker(root), path)
            diff = [k for k in actual if actual[k] != expected[k]]
            if diff:
                raise ValueError(f"{project} {state} differs from rebuild in {diff}")
            print(json.dumps(dict(project=project, state=state, counts=counts, hashes=actual)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path)
    parser.add_argument("--project", choices=EDITS, action="append")
    parser.add_argument(
        "--repeat", type=int, default=0, help="Time warm edits instead of checking parity."
    )
    parser.add_argument(
        "--renames", action="store_true", help="Rename and restore methods in Dapper and pytest."
    )
    args = parser.parse_args()
    if args.repeat < 0:
        parser.error("--repeat must be nonnegative")
    for project in args.project or EDITS:
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "workspace"
            prepare(args.archives, project, root)
            with patch.dict("os.environ", SYNAPSE_DATA_DIR=str(root.parent / "data")):
                replay(project, root, args.repeat, renames=args.renames)


if __name__ == "__main__":
    main()
