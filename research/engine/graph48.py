"""Compare Go invocations on both sides of the compiler/index join."""

import argparse
import json
import os
import sqlite3
import subprocess
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path

type Site = tuple[str, int, int]
type Files = dict[str, list[dict[str, Any]]]


def check(root: Path, packages: list[str]) -> tuple[Files, int]:
    env = dict(
        os.environ,
        GOPROXY="off",
        GOSUMDB="off",
        GOWORK="off",
        GOTOOLCHAIN="local",
        CGO_ENABLED="0",
        GOFLAGS="",
    )
    with TemporaryDirectory() as work:
        checker = Path(work) / "check"
        subprocess.run(
            ["go", "build", "-o", checker, Path(__file__).with_suffix(".go").resolve()],
            env=env,
            check=True,
        )
        manifest = subprocess.check_output(
            [
                "go",
                "list",
                "-mod=readonly",
                "-deps",
                "-export",
                "-json=ImportPath,Dir,GoFiles,Export,DepOnly,Module",
                *packages,
            ],
            cwd=root,
            env=env,
        )
        rows = subprocess.check_output([checker], cwd=root, env=env, input=manifest)
    files = [json.loads(row) for row in rows.splitlines()]
    result = {f["file"]: f["sites"] for f in files}
    if (
        not result
        or len(result) != len(files)
        or any(not (root / path).resolve().is_relative_to(root) for path in result)
    ):
        raise ValueError("Expected distinct compiler inputs under the workspace")
    return result, sum(f["unkeyed"] for f in files)


def predictions(root: Path, files: Files) -> dict[Site, sqlite3.Row]:
    stats = index_workspace(root, force=True)
    if stats.failed_files or "go" not in stats.languages:
        raise ValueError(stats)
    result: dict[Site, sqlite3.Row] = {}
    with closing(sqlite3.connect(db_path(root))) as db:
        db.row_factory = sqlite3.Row
        for row in db.execute("""
            SELECT r.from_file_path, r.start_line, r.start_byte_col,
                   r.resolution, r.usage_kind, c.file_path AS owner, c.start_byte AS caller,
                   t.file_path AS target, t.start_byte AS offset, t.name, t.kind
            FROM relations r
            LEFT JOIN symbols c ON c.id = r.from_symbol_id
            LEFT JOIN symbols t ON t.id = r.to_symbol_id
            WHERE r.kind = 'references'
            """):
            if row[0] not in files:
                continue
            key = row[0], row[1], row[2]
            if key in result:
                raise ValueError(f"Duplicate reference at {key}")
            result[key] = row
    return result


def trusted(row: sqlite3.Row) -> bool:
    return row["resolution"] in {"scoped", "exact"} and row["usage_kind"] == "invocation"


def compare(files: Files, rows: dict[Site, sqlite3.Row]) -> Iterator[dict[str, Any]]:
    seen: set[Site] = set()
    for path, sites in files.items():
        for call in sites:
            key = path, call["Line"], call["Column"]
            if key in seen:
                raise ValueError(f"Duplicate compiler site at {key}")
            seen.add(key)
            row = rows.get(key)
            target = call["Target"]
            eligible = target is not None and call["Caller"] >= 0
            status = "missing"
            if row is not None:
                status = row["resolution"]
                if trusted(row):
                    status = "call"
                if status == "call" or (
                    call["Caller"] >= 0
                    and status == "unique-name"
                    and row["kind"] in {"function", "method"}
                ):
                    ok = (
                        eligible
                        and row["owner"] == path
                        and row["caller"] == call["Caller"]
                        and row["name"] == call["Name"]
                        and row["target"] == target["File"]
                        and row["offset"] == target["Offset"]
                    )
                    status += "-hit" if ok else "-miss"
            if call["Caller"] < 0:
                scope = "no-owner"
            elif target is None:
                scope = "control"
            else:
                scope = "cross" if target["File"] != path else "same"
            candidate = call["Candidate"]
            yield {
                "candidate": ("hit" if target == candidate else "miss") if candidate else None,
                "site": key,
                "compiler": call,
                "index": dict(row) if row is not None else None,
                "scope": scope,
                "status": status,
            }
    for key, row in rows.items():
        if key not in seen and trusted(row):
            yield {
                "site": key,
                "compiler": None,
                "index": dict(row),
                "scope": "unjoined",
                "status": "call-extra",
            }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("packages", nargs="+")
    parser.add_argument("--sites", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    files, unkeyed = check(root, args.packages)
    tally: Counter[str] = Counter()
    candidates: Counter[str] = Counter()
    for row in compare(files, predictions(root, files)):
        if args.sites:
            print(json.dumps(row, sort_keys=True))
        kind = row["compiler"]["Kind"] if row["compiler"] else "-"
        tally["/".join([row["scope"], kind, row["status"]])] += 1
        if row.get("candidate"):
            candidates["/".join([row["scope"], row["candidate"]])] += 1
    if not args.sites:
        print(
            json.dumps(
                {"files": len(files), "counts": tally, "candidate": candidates, "unkeyed": unkeyed},
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
