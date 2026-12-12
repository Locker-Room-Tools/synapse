"""Structural call evidence for TypeScript module functions."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from synapse.core.indexing import ParsedSource, index_workspace, parse_source, references
from synapse.core.watch import WatchWorker, reconcile_workspace
from synapse.core.workspace import db_path


def _trusted(root: Path) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(db_path(root))) as db:
        return db.execute(
            """
            SELECT r.to_name, s.file_path
            FROM relations AS r JOIN symbols AS s ON r.to_symbol_id = s.id
            WHERE r.from_file_path = 'main.ts' AND r.usage_kind = 'invocation'
              AND r.resolution IN ('scoped', 'exact')
            ORDER BY r.start_line, r.start_byte_col
            """
        ).fetchall()


def test_bare_calls_to_local_and_imported_implementations(tmp_path: Path) -> None:
    (tmp_path / "main.ts").write_text(
        "import { run } from './lib.js';\n"
        "export function go(){ const π = 1; local(); run(π); obj.run(); }\n"
        "function local(){}\n"
    )
    (tmp_path / "lib.ts").write_text(
        "export function run(x: number): void;\nexport function run(x: any){}"
    )
    (tmp_path / "other.ts").write_text("function local(){} function run(){}")
    index_workspace(tmp_path)
    assert _trusted(tmp_path) == [("local", "main.ts"), ("run", "lib.ts")]


@pytest.mark.parametrize("writer", ["index", "watch"])
def test_export_and_competitor_updates(tmp_path: Path, writer: str) -> None:
    (tmp_path / "main.ts").write_text("import {run} from './lib.js'; function go(){run()}")
    target = tmp_path / "lib.ts"
    exported = "export function run(){}"
    target.write_text(exported)
    index_workspace(tmp_path)

    def verify(expected: bool) -> None:
        if writer == "index":
            index_workspace(tmp_path)
        else:
            reconcile_workspace(tmp_path)
        assert _trusted(tmp_path) == ([("run", "lib.ts")] if expected else [])

    verify(True)
    for changed in ("function run(){}", exported + "\nif (flag) run = other"):
        target.write_text(changed)
        verify(False)
        target.write_text(exported)
        verify(True)
    for suffix in (".tsx", ".js", ".d.ts"):
        other = tmp_path / ("lib" + suffix)
        other.write_text("// No declarations")
        verify(False)
        other.unlink()
        verify(True)
    target.unlink()
    verify(False)
    target.write_text(exported)
    verify(True)


@pytest.mark.parametrize("binding", ["function run(){}", "import {run} from './lib.js'"])
@pytest.mark.parametrize(
    "caller",
    [
        "function go(run: () => void){run()}",
        "function go(run?: () => void){run()}",
        "function go({run}: Params){return () => run()}",
        "function go(){return run => run()}",
        "function go(){const run = other; run()}",
        "function go(){try {} catch(run){run()}}",
        "function go(){for (const run of runners) run()}",
        "function go(){if (flag) run = other; run()}",
        "function go(){({run} = other); run()}",
        "function go(){(run as any) = other; run()}",
        "function go(){return function run(){run()}}",
        "function go(){eval('run = other'); run()}",
        "function go(){this.run(); obj.run(); other?.run()}",
        "class C {run(){} go(run: Func){run()}}",
        "function go(ru\\u006e: Func){run()}",
    ],
)
def test_shadowed_or_indirect_calls_do_not_gain_proof(
    tmp_path: Path, binding: str, caller: str
) -> None:
    (tmp_path / "main.ts").write_text(f"{binding}\n{caller}")
    (tmp_path / "lib.ts").write_text("export function run(){}")
    index_workspace(tmp_path)
    assert not _trusted(tmp_path)


@pytest.mark.parametrize(
    "binding",
    [
        "import type {run} from './lib.js'",
        "import {type run} from './lib.js'",
        "import {other as run} from './lib.js'",
        "import run from './lib.js'",
        "import {run} from 'lib.js'",
        "import {run} from './lib'",
        "import {run} from '../lib.js'",
        "import {run} from './lib.js'; import {run} from './other.js'",
        "function run(){} function run(){}",
        "if (flag) { function run(){} }",
        "const run = flag ? one : two",
        "function run(){}; function broken(",
    ],
)
def test_unsupported_bindings_do_not_gain_proof(tmp_path: Path, binding: str) -> None:
    (tmp_path / "main.ts").write_text(f"{binding}\nfunction go(){{run()}}")
    (tmp_path / "lib.ts").write_text("export function run(){} export function other(){}")
    index_workspace(tmp_path)
    assert not _trusted(tmp_path)


@pytest.mark.parametrize(
    "target",
    [
        "export default function run(){}",
        "export type {run} from './other.js'",
        "export {run} from './other.js'",
        "export function run(){}; run = other;",
        "export function run(){}; export function run(){}",
        "export declare function run(): void;",
    ],
)
def test_target_requires_a_unique_direct_export(tmp_path: Path, target: str) -> None:
    (tmp_path / "main.ts").write_text("import {run} from './lib.js'; function go(){run()}")
    (tmp_path / "lib.ts").write_text(target)
    (tmp_path / "other.ts").write_text("export function run(){}")
    index_workspace(tmp_path)
    assert not _trusted(tmp_path)


def test_parameters_only_shadow_calls_in_their_own_scope(tmp_path: Path) -> None:
    (tmp_path / "main.ts").write_text(
        "import {run} from './lib.js';\n"
        "function go(run: Func){return () => run()}\n"
        "function use(){run()}"
    )
    (tmp_path / "lib.ts").write_text("export function run(){} function other(run: Func){run()}")
    index_workspace(tmp_path)
    assert _trusted(tmp_path) == [("run", "lib.ts")]


def test_watch_does_not_promote_an_unindexed_export(tmp_path: Path) -> None:
    caller = tmp_path / "main.ts"
    target = tmp_path / "lib.ts"
    caller.write_text("import {run} from './lib.js'; function go(){run()}")
    target.write_text("function run(){}")
    index_workspace(tmp_path)
    assert not _trusted(tmp_path)

    worker = WatchWorker(tmp_path)
    target.write_text("export function run(){}")
    caller.write_text("import {run} from './lib.js'; function go(){return run()}")
    worker.apply_batch(reindex_paths=["main.ts"], remove_paths=[])
    assert not _trusted(tmp_path)
    worker.apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
    assert _trusted(tmp_path) == [("run", "lib.ts")]


def test_watch_does_not_promote_unindexed_caller_bytes(tmp_path: Path) -> None:
    caller = tmp_path / "main.ts"
    target = tmp_path / "lib.ts"
    caller.write_text("import type {run} from './lib.js'; function go(){run()}")
    target.write_text("export function run(){}")
    index_workspace(tmp_path)
    assert not _trusted(tmp_path)

    worker = WatchWorker(tmp_path)
    caller.write_text("import {run} from './lib.js'; function go(){run()}")
    target.write_text("// New declaration line\nexport function run(){}")
    worker.apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
    assert not _trusted(tmp_path)
    worker.apply_batch(reindex_paths=["main.ts"], remove_paths=[])
    assert _trusted(tmp_path) == [("run", "lib.ts")]


@pytest.mark.parametrize("writer", ["index", "watch"])
def test_function_edit_does_not_reparse_unrelated_method_users(
    tmp_path: Path, writer: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "lib.ts"
    initial = "export class API { unrelated() {} }"
    target.write_text(initial)
    (tmp_path / "main.ts").write_text("import {run} from './lib.js'; function go(){run()}")
    (tmp_path / "client.ts").write_text("function other(api: API) { api.unrelated() }")
    index_workspace(tmp_path)
    assert not _trusted(tmp_path)

    def checked(
        path: Path, language: str, source_bytes: bytes, workspace_root: Path | None = None
    ) -> ParsedSource:
        assert path.name != "client.ts"
        return parse_source(path, language, source_bytes, workspace_root)

    monkeypatch.setattr(references, "parse_source", checked)
    for added in (True, False):
        target.write_text(initial + ("\nexport function run(){}" if added else ""))
        if writer == "index":
            index_workspace(tmp_path)
        else:
            WatchWorker(tmp_path).apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
        assert _trusted(tmp_path) == ([("run", "lib.ts")] if added else [])


@pytest.mark.parametrize("linked", ["main.ts", "lib.ts"])
def test_symlinked_modules_do_not_supply_import_proofs(tmp_path: Path, linked: str) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    for name, source in (
        ("main.ts", "import {run} from './lib.js'; function go(){run()}"),
        ("lib.ts", "export function run(){}"),
    ):
        if name == linked:
            (tmp_path / name).write_text(source)
            try:
                (root / name).symlink_to(tmp_path / name)
            except OSError as exc:
                pytest.skip(f"file symlinks unavailable: {exc}")
        else:
            (root / name).write_text(source)
    index_workspace(root)
    assert not _trusted(root)
    with (root / "main.ts").open("a") as stream:
        stream.write("\n")
    index_workspace(root)
    assert not _trusted(root)


def test_pending_sibling_blocks_import_proof_before_its_watch_event(tmp_path: Path) -> None:
    caller = tmp_path / "main.ts"
    caller.write_text("import {run} from './lib.js'; function go(){run()}")
    (tmp_path / "lib.ts").write_text("export function run(){}")
    index_workspace(tmp_path)
    assert _trusted(tmp_path) == [("run", "lib.ts")]

    competitor = tmp_path / "lib.js"
    competitor.write_text("export function run(){}")
    caller.write_text("import {run} from './lib.js'; function go(){return run()}")
    worker = WatchWorker(tmp_path)
    worker.apply_batch(reindex_paths=["main.ts"], remove_paths=[])
    assert not _trusted(tmp_path)
    worker.apply_batch(reindex_paths=["lib.js"], remove_paths=[])
    assert not _trusted(tmp_path)
    competitor.unlink()
    worker.apply_batch(reindex_paths=[], remove_paths=["lib.js"])
    assert _trusted(tmp_path) == [("run", "lib.ts")]
