"""clangd returns identifier ranges and may point an unresolved C call at itself."""

import asyncio
import os
import sys
from pathlib import Path

import pytest

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.semantics import ClangPackage, Evidence, Location, Snapshot, bind
from synapse.core.semantics.lsp import decode_definition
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


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name != "posix":
        pytest.skip("POSIX approval")
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    (root / "rates.h").write_bytes(HEADER)
    (root / "order.c").write_bytes(b'#include "rates.h"\nint total(int n) { return price(n); }')
    return root


BINARY = Path(sys.executable).resolve()
FILES = ("order.c", "rates.h")


@pytest.mark.parametrize(
    "names",
    [
        (),
        ("order.c", "order.c"),
        ("order.c", "rates.hpp"),
        ("rates.h",),
        ("order.c", "../rates.h"),
        ("order.c", "other/rates.h"),
        ("order.c", "extra.cpp"),
        ("order.c",) + tuple(f"r{i}.h" for i in range(8)),
    ],
)
def test_approval_scope(project: Path, names: tuple[str, ...]) -> None:
    with pytest.raises(ValueError):
        ClangPackage.capture(project, BINARY, names)


@pytest.mark.parametrize(
    "directive",
    [
        b'#include "../private.h"',
        b"#include <stdio.h>",
        b"#include FILE",
        b'#include "/private.h"',
        b"#define price(n) bad(n)",
        b'%:include "private.h"',
        b"#pragma clang module import X",
        b'#include "bad.h"\\\n',
    ],
)
def test_unsupported_preprocessing(project: Path, directive: bytes) -> None:
    (project / "order.c").write_bytes(directive)
    with pytest.raises(ValueError):
        ClangPackage.capture(project, BINARY, FILES)


def test_approval_and_input_changes(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package = ClangPackage.capture(project, BINARY, FILES)
    assert package.select("order.c", 2, 28) is None
    assert package.select("rates.h", 1, 19) is None
    site = package.select("order.c", 2, 27)
    assert site
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
    assert asyncio.run(package.definition(site)) == "stale"
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(project))
    (project / "rates.h").rename(project / "other.h")
    (project / "rates.h").symlink_to("other.h")
    assert package.current() is None
    (project / "rates.h").unlink()
    os.link(project / "other.h", project / "rates.h")
    assert package.current() is None
    (project / "rates.h").unlink()
    (project / "rates.h").write_bytes(b"x" * (4 * 1024 * 1024))
    assert package.current() is None


def test_missing_transitive_input(project: Path) -> None:
    (project / "rates.h").write_bytes(b'#include "tax.h"\n' + HEADER)
    package = ClangPackage.capture(project, BINARY, FILES)
    site = package.select("order.c", 2, 27)
    assert site
    assert asyncio.run(package.definition(site)) == "unavailable"


def test_changed_during_lookup(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package = ClangPackage.capture(project, BINARY, FILES)
    site = package.select("order.c", 2, 27)
    assert site
    (project / "compile_commands.json").write_text("[]")
    (project / "private.h").write_text("int secret;")

    async def reply(root: Path, *args: object, **kwargs: object) -> object:
        assert root != project
        assert {file.name for file in root.iterdir()} == {*FILES, "compile_flags.txt"}
        (project / "rates.h").write_bytes(HEADER + b"\n")
        return []

    monkeypatch.setattr("synapse.core.semantics.clangd.request_definition", reply)
    assert asyncio.run(package.definition(site)) == "stale"
