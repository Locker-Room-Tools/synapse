"""Bounded caller excerpts for a witnessed call path."""

import os
from pathlib import Path

from synapse.core.index import ReadProjections, hash_source
from synapse.core.models import Relation, Symbol
from synapse.core.navigation.preview import MAX_FILE_BYTES, read_bounded_source

_RADIUS = 5


def _lines(root: Path, file: str, expected: str | None) -> list[bytes] | str:
    if os.name != "posix":
        return "unsupported-platform"
    if not expected:
        return "source-unavailable"
    try:
        data = read_bounded_source(root, Path(file))
    except (OSError, ValueError):
        return "source-unavailable"
    if len(data) > MAX_FILE_BYTES:
        return "source-too-large"
    if hash_source(data) != expected:
        return "stale"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "malformed-source"
    return data.removesuffix(b"\n").split(b"\n")


def _valid_site(lines: list[bytes], caller: Symbol, site: Relation) -> bool:
    line, column = site.start_line, site.start_byte_col
    if not line or not column or column < 1 or not site.to_name:
        return False
    if not 1 <= caller.start_line <= line <= caller.end_line <= len(lines):
        return False
    name = site.to_name.encode()
    offset = sum(len(row) + 1 for row in lines[: line - 1]) + column - 1
    return (
        caller.start_byte <= offset
        and offset + len(name) <= caller.end_byte
        and lines[line - 1].startswith(name, column - 1)
    )


def path_excerpts(
    reads: ReadProjections,
    root: Path,
    sites: list[tuple[Symbol, Relation]],
    hops: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Read each caller file once and share overlapping windows across hops."""
    files = sorted({caller.file_path for caller, _ in sites})
    hashes = reads.content_hashes_by_path(files)
    excerpts: list[dict[str, object]] = []
    for file in files:
        lines = _lines(root, file, hashes.get(file))
        windows: list[tuple[int, int, int]] = []
        for i, (caller, site) in enumerate(sites):
            if caller.file_path != file:
                continue
            if isinstance(lines, str):
                hops[i]["source_rejected"] = lines
                continue
            if not _valid_site(lines, caller, site) or site.start_line is None:
                hops[i]["source_rejected"] = "invalid-site"
                continue
            first = max(caller.start_line, site.start_line - _RADIUS)
            last = min(caller.end_line, site.start_line + _RADIUS)
            windows.append((first, last, i))
            hops[i]["column"] = site.start_byte_col
            hops[i]["omitted"] = [first - caller.start_line, caller.end_line - last]

        if isinstance(lines, str):
            continue
        start = end = 0
        for first, last, i in sorted(windows):
            if first > end:
                start = first
                excerpts.append({})
            end = max(last, end)
            excerpts[-1] = {
                "lines": [start, end],
                "text": b"\n".join(lines[start - 1 : end]).decode(),
            }
            hops[i]["src"] = len(excerpts) - 1
    return excerpts
