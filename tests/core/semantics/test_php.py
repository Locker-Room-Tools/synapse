"""Approval and PSR-4 membership are independent of structural indexing."""

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.semantics import Evidence, Location, PhpPackage, bind
from synapse.core.workspace import db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX PHPantom")
BINARY = Path(sys.executable).resolve()
CALLER = "src/Order.php"
TARGET = "src/Rates.php"
ORDER = b"<?php namespace App; class Order { function quote() { return Rates::price(); } }"
START = ORDER.index(b"price")
SITE = Location(CALLER, START, START + 5, (0, START))


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path.resolve() / "Shop"
    root.mkdir()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    (root / "src").mkdir()
    (root / CALLER).write_bytes(ORDER)
    (root / TARGET).write_bytes(
        b"<?php namespace App; class Rates { public static function price() { return 7; } }"
    )
    (root / "composer.json").write_text(
        json.dumps({"autoload": {"psr-4": {"App\\": "src/"}}, "scripts": {"test": "ignored"}})
    )
    return root


def test_real_phpantom(project: Path) -> None:
    if "PHP_LSP" not in os.environ:
        pytest.skip("Set PHP_LSP to an approved PHPantom executable")
    binary = Path(os.environ["PHP_LSP"])
    assert not index_workspace(project).failed_files
    index = SymbolIndex(db_file_path(project), read_only=True)
    with index.read_session() as reads:
        assert "price" in {s.name for s in reads.list_symbols_for_file(TARGET)}
    for approved in ((CALLER,), (CALLER, TARGET), (CALLER,)):
        package = PhpPackage.capture(project, binary, approved)
        result = asyncio.run(asyncio.wait_for(package.definition(SITE), 10))
        if TARGET not in approved:
            assert result == "unavailable"
        else:
            assert isinstance(result, Evidence), result
            with index.read_session() as reads:
                handle = bind(reads, result, package.current()).handle
                assert handle and reads.get_symbols_by_handles([handle])[handle].file_path == TARGET


@pytest.mark.parametrize(
    "prefix,directory",
    [("Other\\", "src/"), ("App\\", "other/"), ("App\\", "../src/"), ("App", "src/")],
)
def test_bad_mapping(project: Path, prefix: str, directory: str) -> None:
    (project / "composer.json").write_text(json.dumps({"autoload": {"psr-4": {prefix: directory}}}))
    with pytest.raises(ValueError):
        PhpPackage.capture(project, BINARY, (CALLER, TARGET))


def test_boundary(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package = PhpPackage.capture(project, BINARY, (CALLER,))
    assert set(package.files) == {CALLER, "composer.json"}
    assert b"scripts" not in package.files["composer.json"]
    for names in ((), (CALLER, CALLER), (CALLER, "src/../Rates.php"), (str(project / CALLER),)):
        with pytest.raises(ValueError):
            PhpPackage.capture(project, BINARY, names)
    (project / "src").rename(project / "hidden")
    (project / "src").symlink_to(project / "hidden", target_is_directory=True)
    assert package.current() is None
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
    with pytest.raises(PermissionError):
        PhpPackage.capture(project, BINARY, (CALLER,))


def test_stale_manifest(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package = PhpPackage.capture(project, BINARY, (CALLER, TARGET))
    request = AsyncMock()
    monkeypatch.setattr("synapse.core.semantics.php.request_definition", request)
    (project / "composer.json").write_text((project / "composer.json").read_text() + "\n")
    assert asyncio.run(package.definition(SITE)) == "stale"
    request.assert_not_awaited()


def test_unapproved_reply(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package = PhpPackage.capture(project, BINARY, (CALLER,))
    position = {"line": 0, "character": (project / TARGET).read_bytes().index(b"price")}
    request = AsyncMock(
        return_value={
            "uri": (project / TARGET).as_uri(),
            "range": {"start": position, "end": position},
        }
    )
    monkeypatch.setattr("synapse.core.semantics.php.request_definition", request)
    assert asyncio.run(package.definition(SITE)) == "invalid-target"
    request.assert_awaited_once()
