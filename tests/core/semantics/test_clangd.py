"""clangd returns identifier ranges and may point an unresolved C call at itself."""

import asyncio
import os
from pathlib import Path

import pytest

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.semantics import Evidence, Location, Snapshot, bind
from synapse.core.semantics.lsp import decode_definition, request_definition
from synapse.core.workspace import db_file_path

HEADER = b"static inline int price(int n) { return n * 2; }\n"


def test_name_range_requires_exact_width(tmp_path: Path) -> None:
    files = {"order.c": b"price(1)", "rates.h": HEADER}
    snapshot = Snapshot.capture(
        tmp_path, files, provider="clangd", version="21", build="test", generation="test"
    )
    site = Location("order.c", 0, 5, (0, 0))

    def result(file: str, start: int, width: int, *, ranged: bool = True) -> Evidence | str:
        span = {
            "start": {"line": 0, "character": start},
            "end": {"line": 0, "character": start + width},
        }
        raw = [{"uri": (tmp_path / file).as_uri(), "range": span}]
        return decode_definition(
            tmp_path, snapshot, files, site, raw, manifest="", name_range=ranged
        )

    start = HEADER.index(b"price")
    assert isinstance(result("rates.h", start, 5), Evidence)
    assert result("order.c", 0, 5) == "unavailable"
    assert result("other.h", start, 5) == "invalid-target"
    assert result("rates.h", start + 1, 5) == "invalid-target"
    for width in (0, 4, 6):
        assert result("rates.h", start, width) == "invalid-target"
    assert result("rates.h", start, 5, ranged=False) == "invalid-target"
    assert isinstance(result("rates.h", start, 0, ranged=False), Evidence)


@pytest.mark.parametrize(("language", "header"), [("c", "rates.h"), ("cpp", "rates.hpp")])
def test_real_clangd(tmp_path: Path, language: str, header: str) -> None:
    if "CLANGD_LSP" not in os.environ:
        pytest.skip("Set CLANGD_LSP to an approved clangd executable")
    binary = Path(os.environ["CLANGD_LSP"])
    root = tmp_path / "project"
    root.mkdir()
    caller = f"order.{language}"
    line = b"int total(int n) { return price(n); }"
    source = f'#include "{header}"\n'.encode() + line
    start = source.index(b"price")
    site = Location(caller, start, start + 5, (1, line.index(b"price")))
    files = {caller: source, header: HEADER}
    for name, data in files.items():
        (root / name).write_bytes(data)
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_file_path(root), read_only=True)
    for present in (True, False):
        if not present:
            (root / header).unlink()
            del files[header]
        snapshot = Snapshot.capture(
            root, files, provider="clangd", version="local", build="test", generation="test"
        )
        request = request_definition(
            root,
            binary,
            files,
            site,
            language=language,
            manifest="",
            args=(
                "--background-index=false",
                "--enable-config=false",
                "--clang-tidy=false",
                f"--compile-commands-dir={root}",
            ),
        )
        raw = asyncio.run(asyncio.wait_for(request, 10))
        result = decode_definition(root, snapshot, files, site, raw, manifest="", name_range=True)
        if not present:
            assert result == "unavailable"
            continue
        assert isinstance(result, Evidence)
        with index.read_session() as reads:
            handle = bind(reads, result, snapshot).handle
            assert handle and reads.get_symbols_by_handles([handle])[handle].file_path == header


@pytest.mark.parametrize("header", ["rates.h", "rates.hpp"])
def test_only_declarator_binds(tmp_path: Path, header: str) -> None:
    raw = b"static inline int price(int n) { return n ? price(n - 1) : 0; }"
    (tmp_path / header).write_bytes(raw)
    assert not index_workspace(tmp_path).failed_files
    snapshot = Snapshot.capture(
        tmp_path, {header: raw}, provider="clangd", version="21", build="test", generation="test"
    )

    def location(offset: int) -> Location:
        return Location(header, offset, offset + 5, (0, offset))

    call = location(raw.rindex(b"price"))
    declaration = location(raw.index(b"price"))
    index = SymbolIndex(db_file_path(tmp_path), read_only=True)
    with index.read_session() as reads:
        valid = Evidence(snapshot, call, "reference", "price", (declaration,))
        assert bind(reads, valid, snapshot).handle
        recursive = Evidence(snapshot, call, "reference", "price", (call,))
        assert bind(reads, recursive, snapshot).gap == "invalid"
