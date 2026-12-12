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


_DESCRIPTOR = "import {SyncDescriptor} from './instantiation/common/descriptors.js';\n"
_WRAPPED = "registerSingleton(IService, new SyncDescriptor(Remote, [false], true));"
_CLASS = "export class SyncDescriptor<T> {}"


def test_descriptor_target_and_watch_retarget(workspace: Path) -> None:
    descriptor = workspace / "instantiation/common/descriptors.ts"
    descriptor.write_text(_CLASS)
    client = workspace / "client.ts"
    client.write_text(_IMPORTS + _DESCRIPTOR + "import {Remote} from './remote.js';\n" + _WRAPPED)
    index_workspace(workspace)
    result = _inspect(workspace)
    assert result["payload_complete"]
    (candidate,) = result["candidates"]
    assert candidate["wrapper"] == "SyncDescriptor"
    assert candidate["line"] == 5
    assert candidate["declaration"] == ["remote.ts", 1]
    assert candidate["h"] == symbol_handle(
        SymbolIndex(db_path(workspace)).get_definition("Remote")[0].id
    )

    descriptor.write_text("export class Other {}")
    stale = _inspect(workspace)
    assert stale["coverage"]["skipped"]["stale"] == 1
    assert not stale["candidates"]
    worker = WatchWorker(workspace)
    worker.apply_batch(reindex_paths=["instantiation/common/descriptors.ts"], remove_paths=[])
    assert not _inspect(workspace)["candidates"]

    descriptor.write_text(_CLASS)
    client.write_text(_IMPORTS + _DESCRIPTOR + "class Remote {}\n" + _WRAPPED)
    worker.apply_batch(
        reindex_paths=["instantiation/common/descriptors.ts", "client.ts"], remove_paths=[]
    )
    assert _inspect(workspace)["candidates"][0]["declaration"] == ["client.ts", 4]
    (workspace / "wrong.ts").write_text(_CLASS)
    client.write_text(client.read_text().replace("instantiation/common/descriptors.js", "wrong.js"))
    worker.apply_batch(reindex_paths=["client.ts", "wrong.ts"], remove_paths=[])
    assert not _inspect(workspace)["candidates"]


@pytest.mark.parametrize(
    ("binding", "call"),
    [
        ("class SyncDescriptor {}", _WRAPPED),
        (_DESCRIPTOR.replace("import {", "import type {"), _WRAPPED),
        (_DESCRIPTOR + "SyncDescriptor = other;", _WRAPPED),
        (_DESCRIPTOR, _WRAPPED.replace("new SyncDescriptor", "new fake.SyncDescriptor")),
        (_DESCRIPTOR, _WRAPPED.replace("Remote", "resolve()")),
        (_DESCRIPTOR, _WRAPPED.replace("Remote", "...args")),
        (_DESCRIPTOR, _WRAPPED.replace("Remote, [false], true", "")),
        (_DESCRIPTOR, _WRAPPED.replace("true));", "true), 1);")),
    ],
)
def test_unproven_descriptor(workspace: Path, binding: str, call: str) -> None:
    (workspace / "instantiation/common/descriptors.ts").write_text(_CLASS)
    (workspace / "client.ts").write_text(_IMPORTS + binding + "class Remote {}\n" + call)
    index_workspace(workspace)
    assert not _inspect(workspace)["candidates"]


@pytest.mark.parametrize(
    ("mutation", "found"),
    [
        ("Local.counter++;", True),
        ("Local.counter = 1;", True),
        ("cache[Local.key] = 1;", True),
        ("cache[Local = other] = 1;", False),
        ("Local = other;", False),
        ("({Local} = other);", False),
    ],
)
def test_property_writes_preserve_class_binding(
    workspace: Path, mutation: str, found: bool
) -> None:
    (workspace / "client.ts").write_text(
        _IMPORTS + "class Local {}\n" + mutation + "\nregisterSingleton(IService, Local);"
    )
    index_workspace(workspace)
    assert bool(_inspect(workspace)["candidates"]) is found


def test_property_writes_on_imported_descriptor_and_class(workspace: Path) -> None:
    (workspace / "instantiation/common/descriptors.ts").write_text(_CLASS)
    (workspace / "client.ts").write_text(
        _IMPORTS + _DESCRIPTOR + "import {Remote} from './remote.js';\n"
        "Remote.counter++; SyncDescriptor.counter = 1;\n" + _WRAPPED
    )
    index_workspace(workspace)
    (candidate,) = _inspect(workspace)["candidates"]
    assert candidate["declaration"] == ["remote.ts", 1]
    assert candidate["wrapper"] == "SyncDescriptor"


def _refinement_files(root: Path) -> None:
    common = root / "instantiation/common"
    api = common / "instantiation.ts"
    api.write_text(api.read_text() + "\nexport function refineServiceDecorator(t:any) {return t}")
    (root / "base.ts").write_text(
        "import {createDecorator} from './instantiation/common/instantiation.js';\n"
        "const KEY = 'key';\nexport const Base = createDecorator<Base>(KEY);"
    )
    (root / "token.ts").write_text(
        "import {refineServiceDecorator} from './instantiation/common/instantiation.js';\n"
        "import {Base} from './base.js';\n"
        "const Middle = refineServiceDecorator<Base, Middle>(Base);\n"
        "export const IService = refineServiceDecorator<Middle, IService>(Middle);\n"
        "export interface IService {}"
    )


def test_two_refinements_follow_the_same_service_api(workspace: Path) -> None:
    _refinement_files(workspace)
    index_workspace(workspace)
    anchors = SymbolIndex(db_path(workspace)).get_definition("IService")
    assert len(anchors) == 2
    for symbol in anchors:
        assert _inspect(workspace, symbol.id)["candidates"][0]["implementation"] == "Local"

    base = workspace / "base.ts"
    base.write_text(base.read_text().replace("const KEY", "let KEY"))
    stale = _inspect(workspace)
    assert stale["coverage"]["skipped"] == {"stale": 1}
    assert not stale["candidates"]
    WatchWorker(workspace).apply_batch(reindex_paths=["base.ts"], remove_paths=[])
    assert not _inspect(workspace)["candidates"]


@pytest.mark.parametrize(
    ("target", "before", "after"),
    [
        ("base", "const KEY", "let KEY"),
        ("base", "'key'", "getKey()"),
        ("base", "'key';", "'key'; KEY = 'other';"),
        ("base", "export const Base", "const Base"),
        ("base", "createDecorator<Base>(KEY)", "createDecorator<Base>(LATE); const LATE = 'x'"),
        ("token", "import {Base}", "import type {Base}"),
        ("token", "import {refineServiceDecorator}", "import type {refineServiceDecorator}"),
        ("token", "(Base);", "(IService);"),
        (
            "token",
            "const Middle = refineServiceDecorator<Base, Middle>(Base);",
            "const E = refineServiceDecorator(Base); const Middle = refineServiceDecorator(E);",
        ),
        ("token", "import {Base} from './base.js'", "import {Base} from './token.js'"),
        ("token", "refineServiceDecorator<Middle", "other<Middle"),
    ],
)
def test_unproven_service_chain(workspace: Path, target: str, before: str, after: str) -> None:
    _refinement_files(workspace)
    path = workspace / f"{target}.ts"
    source = path.read_text()
    assert before in source
    path.write_text(source.replace(before, after))
    index_workspace(workspace)
    assert not _inspect(workspace)["candidates"]


def test_refinement_cannot_mix_platforms(workspace: Path) -> None:
    _refinement_files(workspace)
    other = workspace / "other/instantiation/common"
    other.mkdir(parents=True)
    (other / "instantiation.ts").write_text(
        (workspace / "instantiation/common/instantiation.ts").read_text()
    )
    token = workspace / "token.ts"
    token.write_text(token.read_text().replace("./instantiation/", "./other/instantiation/"))
    index_workspace(workspace)
    assert not _inspect(workspace)["candidates"]


def test_imported_refinement_cycle_cannot_prove_a_service(workspace: Path) -> None:
    _refinement_files(workspace)
    (workspace / "base.ts").write_text(
        "import {refineServiceDecorator} from './instantiation/common/instantiation.js';\n"
        "import {IService} from './token.js';\n"
        "export const Base = refineServiceDecorator(IService);"
    )
    index_workspace(workspace)
    result = _inspect(workspace)
    assert result["status"] == "unsupported-factory"
    assert not result["candidates"]


@pytest.mark.parametrize("suffix", ["", " from './token.js'"])
def test_one_verified_token_reexport(workspace: Path, suffix: str) -> None:
    bridge = workspace / "bridge.ts"
    bridge.write_text(f"import {{ IService }} from './token.js';\nexport {{ IService }}{suffix};")
    client = workspace / "client.ts"
    client.write_text(_IMPORTS.replace("token.js", "bridge.js") + _LOCAL)
    index_workspace(workspace)
    (row,) = _inspect(workspace)["candidates"]
    assert row["file"] == "client.ts" and row["via"] == "bridge.ts"
    assert row["declaration"] == ["client.ts", 3]

    competitor = workspace / "bridge.js"
    competitor.write_text("")
    assert not _inspect(workspace)["candidates"]
    competitor.unlink()
    bridge.write_text("import {IService} from './token.js';")
    stale = _inspect(workspace)
    assert not stale["candidates"] and stale["coverage"]["skipped"]["stale"]
    WatchWorker(workspace).apply_batch(reindex_paths=["bridge.ts"], remove_paths=[])
    assert not _inspect(workspace)["candidates"]


def test_reexport_fallback_checks_paths_and_stops_at_one_hop(workspace: Path) -> None:
    nested = workspace / "nested"
    nested.mkdir()
    (nested / "token.ts").write_text((workspace / "token.ts").read_text())
    (nested / "bridge.ts").write_text("import {IService} from './token.js'; export {IService};")
    client = workspace / "client.ts"
    client.write_text(_IMPORTS.replace("token.js", "nested/bridge.js") + _LOCAL)
    index_workspace(workspace)
    key = next(
        s.id
        for s in SymbolIndex(db_path(workspace)).get_definition("IService")
        if s.file_path == "token.ts"
    )
    assert not _inspect(workspace, key)["candidates"]
    (workspace / "first.ts").write_text("import {IService} from './token.js'; export {IService};")
    (nested / "bridge.ts").write_text("import {IService} from '../first.js'; export {IService};")
    index_workspace(workspace)
    assert not _inspect(workspace, key)["candidates"]
    (workspace / "first.ts").write_text(
        "import {IService} from './nested/bridge.js'; export {IService};"
    )
    index_workspace(workspace)
    assert not _inspect(workspace, key)["candidates"]
