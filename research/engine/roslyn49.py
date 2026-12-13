"""Audit C# call sites with the SDK's Roslyn compiler, without building target projects."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path

type Site = tuple[str, int, int, str]
type Record = dict[str, Any]
type Files = dict[str, list[Record]]


def check(
    root: Path,
    source: Path,
    references: list[Path],
    defines: list[str],
    regex_generator: Path | None,
) -> tuple[Files, Counter[str]]:
    config = {
        "Source": str((root / source).resolve().relative_to(root)),
        "References": [str(path.resolve()) for path in references],
        "Defines": defines,
        "RegexGenerator": str(regex_generator.resolve()) if regex_generator else None,
    }
    env = dict(
        os.environ,
        DOTNET_CLI_TELEMETRY_OPTOUT="1",
        DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="true",
    )
    with TemporaryDirectory() as work:
        script = Path(__file__)
        shutil.copy(script.with_suffix(".cs"), work)
        shutil.copy(script.parents[1] / "navigation/compilers/Audit.csproj", work)
        subprocess.run(
            ["dotnet", "build", "--nologo", "-v:q", "-p:RestoreSources=" + work],
            cwd=work,
            env=env,
            check=True,
            stdout=sys.stderr,
        )
        output = subprocess.check_output(
            ["dotnet", Path(work) / "bin/Debug/net11.0/Audit.dll"],
            cwd=root,
            env=env,
            input=json.dumps(config).encode(),
        )
    rows = [json.loads(line) for line in output.splitlines()]
    files = {row["file"]: row["sites"] for row in rows}
    if not files or len(files) != len(rows):
        raise ValueError("Expected distinct compiler inputs")
    unkeyed: Counter[str] = Counter()
    for row in rows:
        unkeyed.update(row["unkeyed"])
    return files, unkeyed


def predictions(root: Path, files: Files) -> dict[Site, Record]:
    stats = index_workspace(root, force=True)
    if stats.failed_files or "csharp" not in stats.languages:
        raise ValueError(stats)
    result: dict[Site, Record] = {}
    with closing(sqlite3.connect(db_path(root))) as db:
        for path, line, col, use, resolution, *ends in db.execute("""
            SELECT r.from_file_path, r.start_line, r.start_byte_col, r.usage_kind,
                   r.resolution, c.file_path, c.start_byte, c.kind, c.name,
                   t.file_path, t.start_byte, t.kind, t.name
            FROM relations r
            LEFT JOIN symbols c ON c.id = r.from_symbol_id
            LEFT JOIN symbols t ON t.id = r.to_symbol_id
            WHERE r.kind = 'references' AND r.usage_kind IN ('invocation', 'object-creation')
            """):
            if path not in files:
                continue
            key = path, line, col, use
            if key in result:
                raise ValueError(f"Duplicate row at {key}")
            fields = ("file", "offset", "kind", "name")
            result[key] = {
                "resolution": resolution,
                "caller": dict(zip(fields, ends[:4], strict=True)),
                "target": dict(zip(fields, ends[4:], strict=True)),
            }
    return result


def compare(files: Files, rows: dict[Site, Record]) -> Iterator[Record]:
    seen: set[Site] = set()
    for path, sites in files.items():
        for call in sites:
            key = path, call["line"], call["col"], call["use"]
            if key in seen:
                raise ValueError(f"Duplicate compiler site at {key}")
            seen.add(key)
            row = rows.get(key)
            target = call["target"]
            if call["caller"] is None:
                scope = "no-owner"
            elif target is None:
                scope = "control"
            else:
                scope = "same" if target["file"] == path else "cross"
            status = row["resolution"] if row else "missing"
            if row and status in {"exact", "scoped", "unique-name"}:
                prefix = "hint" if status == "unique-name" else "call"
                if not call["caller"]:
                    status = prefix + "-excluded"
                elif row["target"] in call["types"]:
                    status = (
                        prefix + "-type"
                        if row["caller"] == call["caller"]
                        else prefix + "-owner-type"
                    )
                elif row["target"] != target:
                    status = prefix + "-target"
                elif row["caller"] != call["caller"]:
                    status = prefix + "-owner"
                else:
                    status = prefix + "-hit"
            yield dict(site=key, compiler=call, index=row, scope=scope, status=status)
    for key, row in rows.items():
        if key not in seen and row["resolution"] in {"exact", "scoped"}:
            yield dict(site=key, compiler=None, index=row, scope="unjoined", status="call-extra")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("source", type=Path, help="Compilation directory relative to root")
    parser.add_argument("--reference", type=Path, action="append", default=[])
    parser.add_argument("--define", action="append", default=[])
    parser.add_argument("--regex-generator", type=Path, help="Trusted SDK regex generator DLL")
    parser.add_argument("--sites", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    files, unkeyed = check(root, args.source, args.reference, args.define, args.regex_generator)
    counts: Counter[str] = Counter()
    for row in compare(files, predictions(root, files)):
        if args.sites:
            print(json.dumps(row, sort_keys=True))
        kind = row["compiler"]["kind"] if row["compiler"] else "-"
        counts["/".join([row["site"][3], row["scope"], kind, row["status"]])] += 1
    if not args.sites:
        print(
            json.dumps({"files": len(files), "counts": counts, "unkeyed": unkeyed}, sort_keys=True)
        )


if __name__ == "__main__":
    main()
