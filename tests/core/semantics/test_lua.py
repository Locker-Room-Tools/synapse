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
    [(), ("../rates.lua",), ("rates.lua", "RATES.lua"), (".luarc.lua",), ("order.lua",) * 9],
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


def test_only_call_field(project: Path) -> None:
    (project / "order.lua").write_text("local p = r.price\nr.price()\nr:price()\n")
    package = LuaPackage.capture(project, BINARY, FILES)
    assert package.select("order.lua", 1, 13) is None
    assert package.select("order.lua", 2, 3) is not None
    assert package.select("order.lua", 2, 1) is None
    assert package.select("order.lua", 3, 3) is None


def test_bind_declaration_only(project: Path) -> None:
    (project / "rates.lua").write_text(
        "local r = {}\nfunction r.price(n) return r.price(n) end\nreturn r\n"
    )
    index_workspace(project)
    package = LuaPackage.capture(project, BINARY, FILES)
    with SymbolIndex(db_file_path(project), read_only=True).read_session() as reads:
        (caller,) = reads.list_symbols_for_file("order.lua")

    async def lookup(column: int) -> str:
        async def answer(root: Path, *args: object, **kwargs: object) -> object:
            assert {p.name for p in root.iterdir()} == set(FILES)
            return [
                {
                    "uri": (root / "rates.lua").as_uri(),
                    "range": {
                        "start": {"line": 1, "character": column},
                        "end": {"line": 1, "character": column + 5},
                    },
                }
            ]

        with patch("synapse.core.semantics.lua.request_definition", answer):
            return await inspect_lua_use(package, symbol_handle(caller.id), 2, COLUMN)

    assert json.loads(asyncio.run(lookup(11)))["definition"]["line"] == 2
    assert json.loads(asyncio.run(lookup(29)))["definition_rejected"] == "invalid"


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


def test_live_lua(project: Path) -> None:
    if "LUA_LS" not in os.environ:
        pytest.skip("Set LUA_LS to an approved LuaLS executable")
    binary = Path(os.environ["LUA_LS"])
    index_workspace(project)
    with SymbolIndex(db_file_path(project), read_only=True).read_session() as reads:
        (caller,) = reads.list_symbols_for_file("order.lua")
        (target,) = reads.list_symbols_for_file("rates.lua")

    def lookup(package: LuaPackage) -> dict[str, object]:
        return dict(
            json.loads(asyncio.run(inspect_lua_use(package, symbol_handle(caller.id), 2, COLUMN)))
        )

    assert (
        lookup(LuaPackage.capture(project, binary, FILES[:1]))["definition_rejected"]
        == "unavailable"
    )
    package = LuaPackage.capture(project, binary, FILES)
    page = lookup(package)
    assert page["coverage"] == {"scope": "saved-lua-definition", "exhaustive": False}
    hit = page["definition"]
    assert isinstance(hit, dict) and hit["h"] == symbol_handle(target.id)
    (project / "rates.lua").write_text("return {}")
    assert lookup(package)["definition_rejected"] == "stale"
