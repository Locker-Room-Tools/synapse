"""Opt-in TypeScript service candidates are distinct from indexed call edges."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.watch import WatchWorker
from synapse.core.workspace import db_path

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Requires bounded POSIX reads")

_IMPORTS = (
    "import {registerSingleton} from './instantiation/common/extensions.js';\n"
    "import {IService} from './token.js';\n"
)
_LOCAL = "class Local {}\nregisterSingleton(IService, Local);\n"


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    common = tmp_path / "instantiation/common"
    common.mkdir(parents=True)
    (common / "extensions.ts").write_text("export function registerSingleton(a:any,b:any) {}")
    (common / "instantiation.ts").write_text("export function createDecorator(s:string) {return s}")
    (tmp_path / "token.ts").write_text(
        "import {createDecorator} from './instantiation/common/instantiation.js';\n"
        "export const IService = createDecorator<IService>('key');\n"
        "export interface IService {}"
    )
    (tmp_path / "client.ts").write_text(_IMPORTS + _LOCAL)
    (tmp_path / "remote.ts").write_text("export class Remote {}")
    index_workspace(tmp_path)
    return tmp_path


def _inspect(root: Path, key: str = "", budget: int = 2400) -> dict[str, Any]:
    index = SymbolIndex(db_path(root))
    if not key:
        key = symbol_handle(index.get_definition("IService")[0].id)
    wire = inspect_symbols(
        index, InspectRequest((key,), mode="di", token_budget=budget), workspace_root=root
    )
    assert len(wire) <= budget * 4
    result: dict[str, Any] = json.loads(wire)
    assert not result["coverage"]["exhaustive"]
    return result


def test_multiple_candidates_from_interface_and_token(workspace: Path) -> None:
    (workspace / "other.ts").write_text(
        _IMPORTS + "import {Remote} from './remote.js';\nregisterSingleton(IService, Remote, 1);"
    )
    index_workspace(workspace)
    index = SymbolIndex(db_path(workspace))
    symbols = index.get_definition("IService")
    assert len(symbols) == 2
    for anchor in symbols:
        result = _inspect(workspace, anchor.id)
        assert result["status"] == "found"
        assert result["payload_complete"]
        local, remote = result["candidates"]
        assert (local["file"], local["line"], local["declaration"]) == (
            "client.ts",
            4,
            ["client.ts", 3],
        )
        assert (remote["line"], remote["declaration"]) == (4, ["remote.ts", 1])
        assert remote["h"] == symbol_handle(index.get_definition("Remote")[0].id)
        assert not index.get_references(anchor.id)


@pytest.mark.parametrize(
    "body",
    [
        "function registerSingleton(a:any,b:any) {}\n" + _LOCAL,
        _IMPORTS.replace("import {IService}", "import type {IService}") + _LOCAL,
        _IMPORTS.replace("token.js", "wrong.js") + _LOCAL,
        _IMPORTS + "abstract class Local {} registerSingleton(IService, Local);",
        _IMPORTS + "@replace class Local {} registerSingleton(IService, Local);",
        _IMPORTS + "import type {Remote} from './remote.js';registerSingleton(IService, Remote);",
        _IMPORTS + "class Local {} if (enabled) registerSingleton(IService, Local);",
        _IMPORTS + "class Local {} Local = other; registerSingleton(IService, Local);",
        _IMPORTS + "class Local {} fake.registerSingleton(IService, Local);",
        _IMPORTS + "class Local {} registerSingleton(IService, new Wrapper(Local));",
    ],
)
def test_unsupported_bindings_do_not_produce_candidates(workspace: Path, body: str) -> None:
    (workspace / "client.ts").write_text(body)
    (workspace / "wrong.ts").write_text((workspace / "token.ts").read_text())
    index_workspace(workspace)
    index = SymbolIndex(db_path(workspace))
    token = next(s for s in index.get_definition("IService") if s.file_path == "token.ts")
    assert _inspect(workspace, token.id)["candidates"] == []


def test_stale_source_and_watch_update(workspace: Path) -> None:
    client = workspace / "client.ts"
    assert _inspect(workspace)["status"] == "found"
    client.write_text(_IMPORTS + _LOCAL.replace("Local", "Updated"))
    stale = _inspect(workspace)
    assert stale["coverage"]["skipped"] == {"stale": 1}
    assert not stale["candidates"] and not stale["payload_complete"]
    WatchWorker(workspace).apply_batch(reindex_paths=["client.ts"], remove_paths=[])
    assert _inspect(workspace)["candidates"][0]["implementation"] == "Updated"
    client.unlink()
    client.symlink_to(workspace / "token.ts")
    assert _inspect(workspace)["coverage"]["skipped"]["unavailable"] == 1


def test_wrong_factory_and_missing_anchor(workspace: Path) -> None:
    token = workspace / "token.ts"
    token.write_text("function createDecorator(){}\n" + token.read_text().split("\n", 1)[1])
    index_workspace(workspace)
    assert _inspect(workspace)["status"] == "unsupported-factory"
    assert _inspect(workspace, "missing")["status"] == "unknown-symbol"


def test_candidate_and_wire_limits(workspace: Path) -> None:
    (workspace / "client.ts").write_text(
        _IMPORTS + "".join(_LOCAL.replace("Local", "LongName" * 10 + str(i)) for i in range(18))
    )
    index_workspace(workspace)
    full = _inspect(workspace)
    assert len(full["candidates"]) == 12
    assert not full["payload_complete"] and full["coverage"]["skipped"]["result-limit"]
    small = _inspect(workspace, budget=500)
    assert 0 < len(small["candidates"]) < len(full["candidates"])
    assert not small["budget"]["complete"]


def test_interface_requires_a_matching_decorator_type(workspace: Path) -> None:
    token = workspace / "token.ts"
    token.write_text(token.read_text().replace("<IService>", "<Other>") + "\ninterface Other {}")
    index_workspace(workspace)
    symbols = SymbolIndex(db_path(workspace)).get_definition("IService")
    result = {s.kind: _inspect(workspace, s.id)["status"] for s in symbols}
    assert result == {"interface": "unsupported-interface", "variable": "found"}


def test_imported_registrar_must_belong_to_the_factory_module_family(workspace: Path) -> None:
    fake = workspace / "other.ts"
    fake.write_text("export function registerSingleton(a:any, b:any){}")
    (workspace / "client.ts").write_text(
        _IMPORTS.replace("./instantiation/common/extensions.js", "./other.js") + _LOCAL
    )
    index_workspace(workspace)
    assert not _inspect(workspace)["candidates"]


def test_pending_competitor_vetoes_remote_class(workspace: Path) -> None:
    (workspace / "client.ts").write_text(
        _IMPORTS + "import {Remote} from './remote.js';\nregisterSingleton(IService, Remote);"
    )
    index_workspace(workspace)
    assert _inspect(workspace)["candidates"][0]["implementation"] == "Remote"
    (workspace / "remote.js").write_text("export class Remote {}")
    assert not _inspect(workspace)["candidates"]
