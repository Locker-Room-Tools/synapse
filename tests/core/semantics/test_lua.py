"""Approved LuaLS inputs and dot-call declaration binding."""

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.cli.main import main
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import inspect_lua_use
from synapse.core.semantics import LuaPackage
from synapse.core.workspace import db_file_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX LuaLS")
FILES = ("order.lua", "rates.lua")
BINARY = Path(sys.executable).resolve()
LINE = 'function total(n) local label = "📦" return rates.price(n) end'
COLUMN = LINE.encode().index(b"price") + 1


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path.resolve()
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    (root / "order.lua").write_text(f'local rates = require "rates"\n{LINE}\n', encoding="utf-8")
    (root / "rates.lua").write_text(
        "local r = {}\nfunction r.price(n) return n * 2 end\nreturn r\n"
    )
    return root


@pytest.mark.parametrize(
    "names",
    [
        (),
        ("../rates.lua",),
        ("cli/../rates.lua",),
        ("/cli/order.lua",),
        ("cli//order.lua",),
        ("cli/./order.lua",),
        ("cli/order.lua", "CLI/ORDER.lua"),
        ("rates.lua", "RATES.lua"),
        (".luarc.lua",),
        tuple(f"file{i}.lua" for i in range(9)),
    ],
)
def test_bad_sources(project: Path, names: tuple[str, ...]) -> None:
    with pytest.raises(ValueError):
        LuaPackage.capture(project, BINARY, names)


def test_approval(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (project / "alias.lua").symlink_to(project / "rates.lua")
    with pytest.raises(OSError):
        LuaPackage.capture(project, BINARY, ("alias.lua",))
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE")
    with pytest.raises(PermissionError):
        LuaPackage.capture(project, BINARY, FILES)


def test_nested_approval_rechecks_directory(project: Path) -> None:
    folder = project / "cli"
    folder.mkdir()
    (project / "order.lua").rename(folder / "order.lua")
    files = ("cli/order.lua", "rates.lua")
    package = LuaPackage.capture(project, BINARY, files)
    folder.rename(project / "original")
    folder.symlink_to(project / "original", target_is_directory=True)
    assert package.current() is None
    with pytest.raises(OSError):
        LuaPackage.capture(project, BINARY, files)


def test_only_call_field(project: Path) -> None:
    (project / "order.lua").write_text("local p = r.price\nr.price()\nr:price()\n")
    package = LuaPackage.capture(project, BINARY, FILES)
    assert package.select("order.lua", 1, 13) is None
    assert package.select("order.lua", 2, 3) is not None
    assert package.select("order.lua", 2, 1) is None
    assert package.select("order.lua", 3, 3) is None


@pytest.mark.parametrize("caller_file", ["order.lua", "cli/tools/order.lua"])
def test_bind_declaration_only(project: Path, caller_file: str) -> None:
    if caller_file != "order.lua":
        (project / caller_file).parent.mkdir(parents=True)
        (project / "order.lua").rename(project / caller_file)
        (project / "cli/ignored.lua").write_text("return {}")
    files = (caller_file, "rates.lua")
    (project / "rates.lua").write_text(
        "local r = {}\nfunction r.price(n) return r.price(n) end\nreturn r\n"
    )
    index_workspace(project)
    package = LuaPackage.capture(project, BINARY, files)
    with SymbolIndex(db_file_path(project), read_only=True).read_session() as reads:
        (caller,) = reads.list_symbols_for_file(caller_file)

    async def lookup(column: int, *, edit: bool = False) -> str:
        async def answer(root: Path, *args: object, **kwargs: object) -> object:
            assert {p.relative_to(root).as_posix() for p in root.rglob("*.lua")} == set(files)
            if edit:
                (project / "rates.lua").write_text("return {}")
            return [
                {
                    "uri": (root / "rates.lua").as_uri(),
                    "range": {
                        "start": {"line": 1, "character": column},
                        "end": {"line": 1, "character": column + 5},
                    },
                }
            ]

        with patch("synapse.core.semantics.modules.request_definition", answer):
            return await inspect_lua_use(package, symbol_handle(caller.id), 2, COLUMN)

    assert json.loads(asyncio.run(lookup(11)))["definition"]["line"] == 2
    assert json.loads(asyncio.run(lookup(29)))["definition_rejected"] == "invalid"
    stale = json.loads(asyncio.run(lookup(11, edit=True)))
    assert stale["definition_rejected"] == "stale" and "definition" not in stale


@pytest.mark.parametrize(
    "flags",
    [
        ["--lua-ls", "x"],
        ["--lua-source", "order.lua"],
        ["--lua-ls", "x", "--lua-source", "order.lua", "--clangd", "clangd"],
    ],
)
def test_bad_flags(flags: list[str]) -> None:
    with patch("synapse.cli.main.run") as run:
        assert main(["serve", "--workspace", ".", *flags]) == 2
        run.assert_not_called()
