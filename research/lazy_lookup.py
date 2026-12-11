"""Measure first verified declaration source before building the workspace index."""

import argparse
import json
import os
import stat
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Literal
from unittest.mock import patch

from synapse.core.index import (
    SourceSlice,
    SymbolIndex,
    hash_source,
    read_verified_source_window,
    symbol_handle,
)
from synapse.core.indexing import index_workspace, iter_source_files, parse_source
from synapse.core.languages import GrammarNotInstalledError, detect_language
from synapse.core.models import Symbol, SymbolKind
from synapse.core.workspace import db_file_path

MAX_FILE_BYTES = 256 * 1024
MAX_SOURCE_LINES = 6
MAX_SOURCE_CHARS = 1200
MAX_MATCHES = 8


@dataclass(frozen=True, slots=True)
class Entry:
    symbol: Symbol
    digest: str

    @property
    def handle(self) -> str:
        return symbol_handle(self.symbol.id)


@dataclass(frozen=True, slots=True)
class Preview:
    status: Literal["verified", "stale", "unavailable"]
    source: SourceSlice | None = None
    relations: Literal["pending"] = "pending"


@dataclass(slots=True)
class Lookup:
    discovered_files: int
    coverage: Literal["partial"] = "partial"
    stop: str = "candidate-list-exhausted"
    scanned_files: int = 0
    oversized_files: int = 0
    unavailable_files: int = 0
    unavailable_grammars: set[str] = field(default_factory=set)
    parsed_files: int = 0
    omitted_matches: int = 0
    entries: list[tuple[Entry, Preview]] = field(default_factory=list)


def _read_bounded(root: Path, path: Path) -> bytes:
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise OSError("lookup requires a workspace-relative source path")
    flags = os.O_RDONLY | os.O_NOFOLLOW
    directory = os.open(root, flags | os.O_DIRECTORY)
    try:
        for part in path.parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        descriptor = os.open(path.name, flags | os.O_NONBLOCK, dir_fd=directory)
    finally:
        os.close(directory)
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError("lookup requires a regular source file")
        return stream.read(MAX_FILE_BYTES + 1)


def read_preview(root: Path, entry: Entry) -> Preview:
    symbol = entry.symbol
    try:
        data = _read_bounded(root, Path(symbol.file_path))
    except OSError:
        return Preview("unavailable")
    if len(data) > MAX_FILE_BYTES or hash_source(data) != entry.digest:
        return Preview("stale")

    lines = data.decode("utf-8", errors="replace").splitlines()
    start = symbol.start_line
    end = min(start + MAX_SOURCE_LINES - 1, symbol.end_line, len(lines))
    if end < start:
        return Preview("unavailable")
    text = "\n".join(lines[start - 1 : end])
    return Preview(
        "verified",
        SourceSlice(
            start,
            end,
            text[:MAX_SOURCE_CHARS],
            end < symbol.end_line or len(text) > MAX_SOURCE_CHARS,
        ),
    )


def lookup(root: Path, name: str, *, scan_limit: int = 512, parse_limit: int = 24) -> Lookup:
    """Scan candidate files for an exact name and verify the first matching file."""
    if os.name != "posix":
        raise RuntimeError("The lazy lookup experiment requires POSIX no-follow reads")
    if not name or scan_limit < 1 or parse_limit < 1:
        raise ValueError("lookup requires a name and positive limits")
    root = root.resolve()
    candidates = sorted(
        iter_source_files(root), key=lambda path: path.stem.casefold() != name.casefold()
    )
    report = Lookup(discovered_files=len(candidates))
    needle = name.encode("utf-8")
    for path in candidates[:scan_limit]:
        report.scanned_files += 1
        try:
            data = _read_bounded(root, path.relative_to(root))
        except OSError:
            report.unavailable_files += 1
            continue
        if len(data) > MAX_FILE_BYTES:
            report.oversized_files += 1
            continue
        # shortcut: byte search misses alternate spellings, widen to scoped AST parsing if needed
        if needle not in data:
            continue

        language = detect_language(path)
        assert language is not None
        if language in report.unavailable_grammars:
            continue
        if report.parsed_files == parse_limit:
            report.stop = "parse-limit"
            break
        try:
            parsed = parse_source(path, language, data, workspace_root=root)
        except GrammarNotInstalledError:
            report.unavailable_grammars.add(language)
            continue
        report.parsed_files += 1
        exact = [
            symbol
            for symbol in parsed.symbols
            if symbol.name == name and symbol.kind != SymbolKind.IMPORT
        ]
        if exact:
            digest = hash_source(data)
            for symbol in exact[:MAX_MATCHES]:
                entry = Entry(symbol, digest)
                preview = read_preview(root, entry)
                if preview.status == "verified":
                    report.entries.append((entry, preview))
                else:
                    report.unavailable_files += 1
                    break
            if report.entries:
                report.stop = "first-verified-file"
                report.omitted_matches = len(exact) - len(report.entries)
                break
    else:
        if report.scanned_files < report.discovered_files:
            report.stop = "scan-limit"
    return report


def _eager_source(root: Path, index: SymbolIndex, name: str) -> list[Symbol]:
    with index.read_session() as reader:
        symbols = [
            symbol
            for symbol in reader.get_definition(name)
            if symbol.name == name and symbol.kind != SymbolKind.IMPORT
        ]
        if symbols:
            first = symbols[0]
            digest = reader.content_hashes_by_path([first.file_path])[first.file_path]
            window = read_verified_source_window(
                root,
                first,
                start_line=first.start_line,
                max_lines=MAX_SOURCE_LINES,
                content_hash=digest,
            )
            if window.slice is None:
                raise ValueError("the eager oracle requires an unchanged corpus")
    return symbols


def assert_parity(root: Path, index: SymbolIndex, report: Lookup) -> None:
    handles = [entry.handle for entry, _ in report.entries]
    with index.read_session() as reader:
        by_handle = reader.get_symbols_by_handles(handles)
        digests = reader.content_hashes_by_path([symbol.file_path for symbol in by_handle.values()])
        for entry, preview in report.entries:
            indexed = by_handle[entry.handle]
            assert indexed == entry.symbol
            assert digests[indexed.file_path] == entry.digest
            window = read_verified_source_window(
                root,
                indexed,
                start_line=indexed.start_line,
                max_lines=MAX_SOURCE_LINES,
                content_hash=entry.digest,
            )
            assert window.slice is not None and preview.source is not None
            assert (preview.source.start_line, preview.source.end_line, preview.source.text) == (
                window.slice.start_line,
                window.slice.end_line,
                window.slice.text[:MAX_SOURCE_CHARS],
            )


def _result(name: str, report: Lookup, elapsed_ms: float) -> dict[str, object]:
    return {
        "name": name,
        "lookup_ms": round(elapsed_ms, 2),
        "matches": len(report.entries),
        "omitted_matches": report.omitted_matches,
        "discovered_files": report.discovered_files,
        "scanned_files": report.scanned_files,
        "parsed_files": report.parsed_files,
        "oversized_files": report.oversized_files,
        "unavailable_files": report.unavailable_files,
        "unavailable_grammars": sorted(report.unavailable_grammars),
        "coverage": report.coverage,
        "stop": report.stop,
        "source": [
            {
                "handle": entry.handle,
                "id": entry.symbol.id,
                "file": entry.symbol.file_path,
                "span": [entry.symbol.start_line, entry.symbol.end_line],
                "hash": entry.digest,
                **asdict(preview),
            }
            for entry, preview in report.entries
        ],
    }


def benchmark(root: Path, names: list[str], scan_limit: int, *, probe_only: bool = False) -> None:
    runs = []
    for name in names:
        started = perf_counter()
        report = lookup(root, name, scan_limit=scan_limit)
        row = _result(name, report, (perf_counter() - started) * 1000)
        if probe_only:
            print(json.dumps(row), flush=True)
        else:
            runs.append((name, report, row))

    if probe_only:
        return
    with (
        TemporaryDirectory(prefix="synapse-lazy-") as data_dir,
        patch.dict(os.environ, {"SYNAPSE_DATA_DIR": data_dir}),
    ):
        eager_started = perf_counter()
        stats = index_workspace(root, force=True)
        index = SymbolIndex(db_file_path(root))
        eager_ms = (perf_counter() - eager_started) * 1000
        print(
            json.dumps({"eager_build_ms": round(eager_ms, 2), "eager_files": stats.indexed_files})
        )
        for name, report, row in runs:
            started = perf_counter()
            eager = _eager_source(root, index, name)
            eager_source_ms = eager_ms + (perf_counter() - started) * 1000
            assert_parity(root, index, report)
            row["eager_source_ms"] = round(eager_source_ms, 2) if eager else None
            row["eager_matches"] = len(eager)
            print(json.dumps(row))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("names", nargs="+")
    parser.add_argument("--scan-limit", type=int, default=512)
    parser.add_argument("--probe-only", action="store_true")
    args = parser.parse_args()
    benchmark(
        args.root.resolve(strict=True), args.names, args.scan_limit, probe_only=args.probe_only
    )


if __name__ == "__main__":
    main()
