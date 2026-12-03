"""Research probe for a first class definition before workspace indexing."""

import argparse
import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from time import perf_counter

from synapse.core.index import hash_source, read_verified_source_window, symbol_handle
from synapse.core.indexing import iter_source_files, parse_source
from synapse.core.languages import detect_language
from synapse.core.models import Symbol, SymbolKind


def inspect(root: Path, entry: tuple[Symbol, str]) -> dict[str, object]:
    symbol, digest = entry
    window = read_verified_source_window(
        root, symbol, start_line=symbol.start_line, max_lines=6, content_hash=digest
    )
    if window.slice is None:
        return {"source_status": "stale" if window.stale else "unavailable"}
    return {
        "handle": symbol_handle(symbol.id),
        "id": symbol.id,
        "path": symbol.file_path,
        "hash": digest,
        "span": [symbol.start_line, symbol.end_line],
        "lines": [window.slice.start_line, window.slice.end_line],
        "text": window.slice.text,
        "source_status": "verified",
        "incoming_relations": "pending",
        "outgoing_relations": "pending",
    }


def lookup(root: Path, names: list[str]) -> None:
    started = perf_counter()
    stems: dict[str, list[Path]] = defaultdict(list)
    for path in iter_source_files(root):
        if detect_language(path) in ("typescript", "tsx"):
            stems[path.stem.casefold()].append(path)
    discovered = perf_counter()
    entries: dict[str, tuple[Symbol, str]] = {}
    for number, name in enumerate(names):
        queried = perf_counter()
        candidates = sorted(stems.get(name.casefold(), []))
        handles = []
        for path in candidates:
            data = path.read_bytes()
            language = detect_language(path)
            assert language is not None
            parsed = parse_source(path, language, data, workspace_root=root)
            for symbol in parsed.symbols:
                if symbol.kind == SymbolKind.CLASS and symbol.name == name:
                    handle = symbol_handle(symbol.id)
                    entries[handle] = symbol, hash_source(data)
                    handles.append(handle)
        matches = [inspect(root, entries[h]) for h in handles]
        finished = perf_counter()
        repeat_ms = None
        if handles:
            repeat_start = perf_counter()
            assert inspect(root, entries[handles[0]]) == matches[0]
            repeat_ms = (perf_counter() - repeat_start) * 1000
        print(
            json.dumps(
                {
                    "name": name,
                    "coverage": "partial: TypeScript and TSX files with exact case-folded stem",
                    "eligible_ts_files": sum(map(len, stems.values())),
                    "candidate_files": len(candidates),
                    "discovery_ms": round((discovered - started) * 1000, 3),
                    "lookup_ms": round((finished - queried) * 1000, 3),
                    "first_response_ms": round((finished - started) * 1000, 3)
                    if number == 0
                    else None,
                    "repeat_handle_ms": round(repeat_ms, 3) if repeat_ms is not None else None,
                    "matches": matches,
                }
            )
        )


def compare(database: Path, trial: Path) -> None:
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        by_name: dict[str, list[bool]] = defaultdict(list)
        for name, path in db.execute(
            "SELECT name, file_path FROM symbols WHERE kind='class' "
            "AND language IN ('typescript','tsx')"
        ):
            by_name[name].append(Path(path).stem.casefold() == name.casefold())
        print(
            json.dumps(
                {
                    "class_rows": sum(map(len, by_name.values())),
                    "rows_with_matching_stem": sum(sum(matches) for matches in by_name.values()),
                    "distinct_class_names": len(by_name),
                    "names_with_any_matching_stem": sum(
                        any(matches) for matches in by_name.values()
                    ),
                    "names_with_all_stems_matching": sum(
                        all(matches) for matches in by_name.values()
                    ),
                }
            )
        )
        indexed_files = db.execute(
            "SELECT count(*) FROM files WHERE language IN ('typescript','tsx')"
        ).fetchone()[0]
        for line in trial.read_text().splitlines():
            row = json.loads(line)
            assert row["eligible_ts_files"] == indexed_files
            indexed = {
                handle: (identity, path, start, end, digest)
                for handle, identity, path, start, end, digest in db.execute(
                    "SELECT s.handle, s.id, s.file_path, s.start_line, s.end_line, f.content_hash "
                    "FROM symbols s JOIN files f ON f.id = s.file_id "
                    "WHERE s.kind = 'class' AND s.name = ? AND s.language IN ('typescript', 'tsx')",
                    (row["name"],),
                )
            }
            expected = {
                handle
                for handle, fields in indexed.items()
                if Path(fields[1]).stem.casefold() == row["name"].casefold()
            }
            assert sorted(m["handle"] for m in row["matches"]) == sorted(expected)
            for match in row["matches"]:
                assert match["source_status"] == "verified"
                assert indexed[match["handle"]] == (
                    match["id"],
                    match["path"],
                    *match["span"],
                    match["hash"],
                )
            print(
                json.dumps(
                    {
                        "name": row["name"],
                        "verified_matches": len(row["matches"]),
                        "eager_matches": len(indexed),
                    }
                )
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    probe = modes.add_parser("probe")
    probe.add_argument("root", type=Path)
    probe.add_argument("names", nargs="+")
    check = modes.add_parser("compare")
    check.add_argument("database", type=Path)
    check.add_argument("trial", type=Path)
    args = parser.parse_args()
    if args.action == "probe":
        lookup(args.root.resolve(), args.names)
    else:
        compare(args.database, args.trial)
