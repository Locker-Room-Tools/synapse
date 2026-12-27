"""Swift saved-file lookup with real SourceKit-LSP and controlled late replies."""

import asyncio
import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.languages import missing_grammars
from synapse.core.navigation import inspect_swift_definition
from synapse.core.semantics import Evidence, Location, SwiftPackage
from synapse.core.workspace import db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX SourceKit pilot")
BINARY = Path(sys.executable).resolve()
MANIFEST = """// swift-tools-version: 6.0
import PackageDescription
let package = Package(name: "Probe", targets: [.target(name: "Probe", path: ".")])
"""
ORDER = "func quote() -> [Int] { /* 📦 */ return [Rates.price(), Rates.price(7)] }\n"
FIRST = ORDER.encode().index(b"price") + 1
SECOND = ORDER.encode().rindex(b"price") + 1


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path.resolve() / "Probe"
    root.mkdir()
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    (root / "Package.swift").write_text(MANIFEST)
    (root / "Order.swift").write_text(ORDER, encoding="utf-8")
    (root / "Route.swift").write_text("typealias Rates = East\n")
    for name, value in (("East", 11), ("West", 21)):
        (root / f"{name}.swift").write_text(
            f"""struct {name} {{
    /* 📦 */ static func price() -> Int {{ {value} }}
    /* 📦 */ static func price(_ n: Int) -> Int {{ {value + 1} }}
}}
""",
            encoding="utf-8",
        )
    return root


def lookup(root: Path, binary: Path, column: int = FIRST) -> dict[str, Any]:
    page = asyncio.run(inspect_swift_definition(root, binary, "Order.swift", 1, column))
    assert len(page.encode()) <= 1024
    return dict(json.loads(page))


def test_real_sourcekit(package: Path) -> None:
    if "SWIFT_LSP" not in os.environ:
        pytest.skip("Set SWIFT_LSP to an approved SourceKit-LSP executable")
    binary = Path(os.environ["SWIFT_LSP"])
    root = package
    assert not index_workspace(root).failed_files
    index = SymbolIndex(db_file_path(root), read_only=True)

    def graph() -> list[tuple[Any, ...]]:
        with index.read_session() as reads:
            return [
                tuple(row)
                for row in reads.connection.execute("SELECT * FROM relations ORDER BY id")
            ]

    before = graph()
    first = lookup(root, binary)
    second = lookup(root, binary, SECOND)
    for result, n in ((first, 11), (second, 12)):
        assert result.get("file") == "East.swift", result
        assert f"{{ {n} }}" in result["source"] and not result["truncated"]
        assert result["role"] == "reference"
        with index.read_session() as reads:
            symbol = reads.get_symbols_by_handles([result["h"]])[result["h"]]
            assert (symbol.file_path, symbol.start_line) == ("East.swift", result["line"])
    assert first["h"] != second["h"] and before == graph()
    (root / "Route.swift").write_text("typealias Rates = West\n")
    assert lookup(root, binary) == {"gap": "stale"}
    assert not index_workspace(root).failed_files
    moved = lookup(root, binary)
    assert moved.get("file") == "West.swift" and "{ 21 }" in moved["source"], moved


def test_reject_before_launch(package: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    query = AsyncMock()
    monkeypatch.setattr(SwiftPackage, "definition", query)
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(package.parent))
    assert lookup(package, BINARY) == {"gap": "untrusted"}
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(package))
    assert lookup(package, package / "Order.swift") == {"gap": "untrusted"}
    assert lookup(package, package.parent / "missing") == {"gap": "unavailable"}
    extra = package / "Other.swift"
    extra.symlink_to(package / "Order.swift")
    assert lookup(package, BINARY) == {"gap": "unsupported-package"}
    extra.unlink()
    extra.hardlink_to(package / "Order.swift")
    assert lookup(package, BINARY) == {"gap": "unsupported-package"}
    extra.unlink()
    (package / "Package.swift").write_text(
        MANIFEST.replace("targets:", 'dependencies: [.package(path: "../other")], targets:')
    )
    assert lookup(package, BINARY) == {"gap": "unsupported-package"}
    query.assert_not_awaited()


@pytest.fixture
def indexed(package: Path) -> SwiftPackage:
    if "swift" in missing_grammars():
        pytest.skip("Swift grammar required")
    assert not index_workspace(package).failed_files
    return SwiftPackage.capture(package, BINARY)


def test_points(indexed: SwiftPackage) -> None:
    root = indexed.snapshot.root
    site = indexed.select("Order.swift", 1, FIRST)
    assert site
    assert lookup(root, BINARY, FIRST + 1) == {"gap": "unsupported-site"}
    assert lookup(root, BINARY, 0) == {"gap": "unsupported-site"}
    pos = dict(line=1, character=25)
    point = dict(uri=(root / "East.swift").as_uri(), range=dict(start=pos, end=pos))
    assert indexed._decode(root, site, []) == "unavailable"
    assert indexed._decode(root, site, [point, point]) == "ambiguous"
    assert (
        indexed._decode(root, site, dict(point, uri=(root.parent / "East.swift").as_uri()))
        == "invalid-target"
    )
    assert isinstance(indexed._decode(root, site, point), Evidence)
    pos["character"] += 1
    assert indexed._decode(root, site, point) == "invalid-target"


def fact(package: SwiftPackage, site: Location) -> Evidence:
    start = package.files["East.swift"].index(b"price")
    return Evidence(
        package.snapshot,
        site,
        "reference",
        "price",
        (Location("East.swift", start, start + 5, ()),),
    )


def test_wrong_origin(indexed: SwiftPackage, monkeypatch: pytest.MonkeyPatch) -> None:
    root = indexed.snapshot.root
    site = indexed.select("Order.swift", 1, FIRST)
    assert site
    reply = fact(indexed, site)
    query = AsyncMock(return_value=reply)
    monkeypatch.setattr(SwiftPackage, "definition", query)
    assert lookup(root, BINARY, SECOND) == {"gap": "stale"}
    query.return_value = replace(reply, snapshot=replace(reply.snapshot, generation="old"))
    assert lookup(root, BINARY) == {"gap": "stale"}


@pytest.mark.parametrize("change", ["edit", "restore", "revoke", "add"])
def test_drift(indexed: SwiftPackage, monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    root = indexed.snapshot.root

    async def delayed(package: SwiftPackage, site: Location) -> Evidence:
        route = root / "Route.swift"
        if change == "revoke":
            monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
        elif change == "add":
            (root / "New.swift").write_text("struct Extra {}\n")
        else:
            route.write_text("typealias Rates = West\n")
            if change == "restore":
                route.write_bytes(package.files[route.name])
        return fact(package, site)

    monkeypatch.setattr(SwiftPackage, "definition", delayed)
    assert lookup(root, BINARY) == {"gap": "stale"}


def test_bounds(indexed: SwiftPackage, monkeypatch: pytest.MonkeyPatch) -> None:
    root = indexed.snapshot.root
    target = root / "East.swift"

    async def answer(package: SwiftPackage, site: Location) -> Evidence:
        return fact(package, site)

    monkeypatch.setattr(SwiftPackage, "definition", answer)
    target.write_text(target.read_text().replace("{ 11 }", "{\n" + "\n" * 6 + "11\n}"))
    assert not index_workspace(root).failed_files
    result = lookup(root, BINARY)
    assert result["truncated"] and len(result["source"].split("\n")) == 5
    target.write_text(target.read_text().replace("📦", "📦" * 260))
    assert not index_workspace(root).failed_files
    assert lookup(root, BINARY) == {"gap": "budget"}
