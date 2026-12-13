"""Structural call evidence for TypeScript module functions."""

import sqlite3
from collections import OrderedDict
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest
from tree_sitter import Parser

from synapse.core.indexing import (
    ParsedSource,
    extract_references,
    hash_source,
    index_workspace,
    parse_file,
    parse_source,
    references,
)
from synapse.core.indexing.module_calls import module_bindings
from synapse.core.languages.grammars import get_installed_language
from synapse.core.watch import WatchWorker, reconcile_workspace
from synapse.core.workspace import db_path
from tests.core.indexing.test_worktrees import _rows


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
        "function local(){}\n",
        encoding="utf-8",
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


def test_joint_query_preserves_module_and_usage_partitions(tmp_path: Path) -> None:
    path = tmp_path / "main.ts"
    source = """import { run } from './lib.js';
export function café() {
    function inner() { return run(); }
    const wrapper = (run: () => void) => run();
    return inner();
}
export class Base { go() {} }
class Child extends Base { go() { super.go(); this.next(); } }
Object.defineProperty(other, 'go', {});
""".encode()
    path.write_bytes(source)
    parsed = parse_source(path, "typescript", source, tmp_path)
    grammar = get_installed_language("typescript")
    tree = Parser(grammar).parse(source)
    assert parsed.scope.module is not None
    assert parsed.scope.module == module_bindings(
        "typescript", grammar, tree, source, parsed.symbols
    )
    assert parsed.symbols == parse_file(path, "typescript", tmp_path)
    assert parsed.references == extract_references(path, "typescript", parsed.symbols, tmp_path)
    assert parsed.scope.module.imports == {"run": "./lib.js"}
    assert len(parsed.scope.module.calls) == 3


def test_incomplete_typescript_keeps_symbols_without_module_proofs(tmp_path: Path) -> None:
    path = tmp_path / "main.ts"
    code = b"export function run() {} function go() { run(); }"
    for suffix in (b"", b" function broken(", b""):
        parsed = parse_source(path, "typescript", code + suffix, tmp_path)
        assert any(symbol.name == "run" for symbol in parsed.symbols)
        assert any(site.name == "run" for site in parsed.references)
        assert (parsed.scope.module is None) == bool(suffix)


@pytest.mark.parametrize("writer", ["watch", "index"])
def test_import_updates_revisit_only_callers_with_changed_evidence(
    tmp_path: Path, writer: str
) -> None:
    target = tmp_path / "lib.ts"
    exported = "export function shift(x: number) { return x + 1; }"
    target.write_text(exported)
    (tmp_path / "main.ts").write_text("import {shift} from './lib.js'; function go(){shift(1)}")
    (tmp_path / "other.ts").write_text(exported)
    (tmp_path / "client.ts").write_text(
        "import {shift} from './other.js'; function f(xs: number[]){xs.shift(); shift(2)}"
    )
    index_workspace(tmp_path)
    worker = WatchWorker(tmp_path)

    def update(source: str) -> set[str]:
        target.write_text(source)
        with patch.object(references, "parse_source", wraps=parse_source) as parse:
            if writer == "index":
                assert index_workspace(tmp_path).indexed_files == 1
            else:
                result = worker.apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
                assert result.indexed_files == 1
            return {call.args[0].name for call in parse.call_args_list}

    expected = [("shift", "lib.ts")]
    assert _trusted(tmp_path) == expected
    assert not update(exported + "\n")
    assert not update(exported.replace("+ 1", "- 1"))
    assert _trusted(tmp_path) == expected
    assert update(exported.removeprefix("export ")) == {"main.ts"}
    assert not _trusted(tmp_path)
    assert update(exported) == {"main.ts"}
    assert _trusted(tmp_path) == expected
    assert update(exported + "\nshift = replacement;") == {"main.ts"}
    assert not _trusted(tmp_path)
    assert update(exported) == {"main.ts"}
    assert _trusted(tmp_path) == expected


def test_retargeted_import_follows_new_path_and_checks_incomplete_proofs(tmp_path: Path) -> None:
    main = tmp_path / "main.ts"
    source = "import {run} from './first.js'; function go(){run()}"
    main.write_text(source)
    lib = "export function run(){}"
    first, second = tmp_path / "first.ts", tmp_path / "second.ts"
    first.write_text(lib)
    second.write_text(lib)
    index_workspace(tmp_path)
    worker = WatchWorker(tmp_path)
    main.write_text(source.replace("first.js", "second.js"))
    worker.apply_batch(reindex_paths=["main.ts"], remove_paths=[])
    assert _trusted(tmp_path) == [("run", "second.ts")]
    with closing(sqlite3.connect(db_path(tmp_path))) as db:
        assert db.execute(
            "SELECT value FROM python_import_facts WHERE file_id='main.ts' AND kind='dep:path'"
        ).fetchall() == [("second.ts",)]
        assert (
            db.execute(
                "DELETE FROM python_import_facts WHERE file_id='main.ts' AND kind='ts:module'"
            ).rowcount
            == 1
        )
        db.commit()
    with patch.object(references, "parse_source", wraps=parse_source) as parse:
        first.write_text("function run(){}")
        worker.apply_batch(reindex_paths=["first.ts"], remove_paths=[])
        assert not parse.called
        second.write_text(lib + "\n")
        worker.apply_batch(reindex_paths=["second.ts"], remove_paths=[])
        assert [call.args[0].name for call in parse.call_args_list] == ["main.ts"]
    assert _trusted(tmp_path) == [("run", "second.ts")]


def test_named_and_super_calls_share_one_module_without_hiding_export_changes(
    tmp_path: Path,
) -> None:
    (tmp_path / "main.ts").write_text(
        "import {Base, run} from './lib.js'; class C extends Base { f(){ run(); super.step() } }"
    )
    target = tmp_path / "lib.ts"
    source = "export function run(){}\nexport class Base { step() {} }"
    target.write_text(source)
    index_workspace(tmp_path)
    worker = WatchWorker(tmp_path)
    both = [("run", "lib.ts"), ("step", "lib.ts")]
    assert _trusted(tmp_path) == both
    for new_source, expected in [
        (source.removeprefix("export "), both[1:]),
        (source.replace("step()", "private step()"), both[:1]),
        (source, both),
    ]:
        target.write_text(new_source)
        worker.apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
        assert _trusted(tmp_path) == expected


@pytest.mark.parametrize("writer", ["watch", "index"])
def test_export_edits_reuse_only_proven_unaffected_calls(tmp_path: Path, writer: str) -> None:
    target = tmp_path / "lib.ts"
    original = "export function keep(){}\nexport class Base { step() {} }"
    addition = "\nexport function extra(){}"
    target.write_text(original)
    (tmp_path / "other.ts").write_text("export function other(){}")
    (tmp_path / "main.ts").write_text(
        "import {keep, Base} from './lib.js'; import {other} from './other.js';"
        "class C extends Base { go(){ keep(); other(); super.step() } }"
    )
    (tmp_path / "direct.ts").write_text("import {extra} from './lib.js'; function go(){ extra() }")
    (tmp_path / "alias.ts").write_text(
        "import {keep, extra as local} from './lib.js'; function go(){ keep(); local() }"
    )
    (tmp_path / "barrel.ts").write_text("export {extra} from './lib.js'")
    (tmp_path / "indirect.ts").write_text(
        "import {extra} from './barrel.js'; function go(){ extra() }"
    )
    index_workspace(tmp_path)

    def update(source: str) -> set[str]:
        target.write_text(source)
        with patch.object(references, "parse_source", wraps=parse_source) as parse:
            if writer == "index":
                assert index_workspace(tmp_path).indexed_files == 1
            else:
                WatchWorker(tmp_path).apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
        actual = _rows(tmp_path)
        index_workspace(tmp_path, force=True)
        assert actual == _rows(tmp_path)
        return {call.args[0].name for call in parse.call_args_list}

    for source in (original + addition, original):
        parsed = update(source)
        assert {"direct.ts", "indirect.ts"} <= parsed
        assert parsed.isdisjoint({"main.ts", "alias.ts"})

    # A simultaneous change to an existing binding must fail the prior digest.
    assert "main.ts" in update(original.removeprefix("export ") + addition)
    assert "main.ts" in update(original)
    assert "main.ts" in update(original.replace("step()", "private step()") + addition)


def test_reused_caller_checks_every_import_before_advancing_fingerprints(tmp_path: Path) -> None:
    main = tmp_path / "main.ts"
    main.write_text("import {a} from './a.js'; import {b} from './b.js'; function go(){ a(); b() }")
    for name in ("a", "b"):
        (tmp_path / f"{name}.ts").write_text(f"export function {name}(){{}}")
    index_workspace(tmp_path)

    def update(paths: list[str]) -> bool:
        with patch.object(references, "parse_source", wraps=parse_source) as parse:
            WatchWorker(tmp_path).apply_batch(reindex_paths=paths, remove_paths=[])
        return any(call.args[0] == main for call in parse.call_args_list)

    for name in ("a", "b"):
        with (tmp_path / f"{name}.ts").open("a") as stream:
            stream.write(f"\nexport function extra_{name}(){{}}")
    assert not update(["a.ts", "b.ts"])
    assert _trusted(tmp_path) == [("a", "a.ts"), ("b", "b.ts")]

    # The second edit has reached disk, but only the first event has arrived.
    (tmp_path / "a.ts").write_text("export function a(){}")
    (tmp_path / "b.ts").write_text("function b(){}")
    assert update(["a.ts"])
    assert _trusted(tmp_path) == [("a", "a.ts")]
    assert update(["b.ts"])
    actual = _rows(tmp_path)
    index_workspace(tmp_path, force=True)
    assert actual == _rows(tmp_path)


def _index_with_missing_import(root: Path) -> tuple[Path, Path]:
    main = root / "main.ts"
    main.write_text(
        "import {run} from './lib.js'; import {log} from './extra.js'; function go(){run(); log()}"
    )
    lib = root / "lib.ts"
    lib.write_text("export function run(){}")
    index_workspace(root)
    return main, lib


@pytest.mark.parametrize("writer", ["watch", "index"])
def test_missing_import_reuse_tracks_target_creation_and_removal(
    tmp_path: Path, writer: str
) -> None:
    main, lib = _index_with_missing_import(tmp_path)
    extra = tmp_path / "extra.ts"

    def update(path: Path) -> bool:
        with patch.object(references, "parse_source", wraps=parse_source) as parse:
            if writer == "index":
                index_workspace(tmp_path)
            else:
                WatchWorker(tmp_path).apply_batch(
                    reindex_paths=[path.name] if path.exists() else [],
                    remove_paths=[] if path.exists() else [path.name],
                )
        actual = _rows(tmp_path)
        index_workspace(tmp_path, force=True)
        assert actual == _rows(tmp_path)
        return any(call.args[0] == main for call in parse.call_args_list)

    lib.write_text("export function run(){}\nexport function unused(){}")
    assert not update(lib)
    assert _trusted(tmp_path) == [("run", "lib.ts")]
    # No declaration name changes to trigger the fallback.
    extra.write_text("// empty module")
    assert update(extra)
    extra.write_text("export function log(){}")
    assert update(extra)
    assert _trusted(tmp_path) == [("run", "lib.ts"), ("log", "extra.ts")]
    extra.unlink()
    assert update(extra)
    assert _trusted(tmp_path) == [("run", "lib.ts")]
    lib.write_text("export function run(){}")
    assert not update(lib)


@pytest.mark.parametrize("pending", ["extra.ts", "extra.d.ts", "dangling", "caller"])
def test_pending_change_blocks_missing_import_reuse(tmp_path: Path, pending: str) -> None:
    main, lib = _index_with_missing_import(tmp_path)
    if pending == "caller":
        main.write_text(main.read_text() + "\n")
    elif pending == "dangling":
        try:
            (tmp_path / "extra.ts").symlink_to(tmp_path / "absent.ts")
        except OSError as exc:
            pytest.skip(f"file symlinks unavailable: {exc}")
    else:
        (tmp_path / pending).write_text("export function log(){}")
    lib.write_text("export function run(){ return 1 }")
    with patch.object(references, "parse_source", wraps=parse_source) as parse:
        WatchWorker(tmp_path).apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
        assert any(call.args[0] == main for call in parse.call_args_list)
    if pending != "caller":
        assert _trusted(tmp_path) == [("run", "lib.ts")]
    with closing(sqlite3.connect(db_path(tmp_path))) as db:
        assert not db.execute(
            "SELECT value FROM python_import_facts WHERE file_id='main.ts' AND kind='ts:module'"
        ).fetchall()


@pytest.mark.parametrize("writer", ["watch", "index"])
def test_caller_edits_reuse_verified_exports_and_inherited_methods(
    tmp_path: Path, writer: str
) -> None:
    main = tmp_path / "main.ts"
    main.write_text(
        "import {Base, run} from './lib.js'; class C extends Base { f(){ run(); super.step() } }"
    )
    lib = tmp_path / "lib.ts"
    lib.write_text("export function run(){} export class Base { step(){} }")
    index_workspace(tmp_path)

    def update() -> list[str]:
        main.write_text(main.read_text() + "\n")
        with patch.object(references, "parse_source", wraps=parse_source) as parse:
            if writer == "index":
                index_workspace(tmp_path)
            else:
                WatchWorker(tmp_path).apply_batch(reindex_paths=["main.ts"], remove_paths=[])
        actual = _rows(tmp_path)
        index_workspace(tmp_path, force=True)
        assert _rows(tmp_path) == actual
        return [call.args[0].name for call in parse.call_args_list]

    assert update() == ["lib.ts"]
    assert update() == []
    assert _trusted(tmp_path) == [("run", "lib.ts"), ("step", "lib.ts")]
    lib.write_text("function run(){} export class Base { other(){} }")
    index_workspace(tmp_path)
    assert update() == ["lib.ts"]
    assert update() == []
    assert _trusted(tmp_path) == []


@pytest.mark.parametrize("pending", ["modified", "deleted", "competitor", "symlink"])
def test_warm_target_cache_cannot_certify_pending_changes(tmp_path: Path, pending: str) -> None:
    main, lib = _index_with_missing_import(tmp_path)
    worker = WatchWorker(tmp_path)

    def edit() -> None:
        main.write_text(main.read_text() + "\n")
        worker.apply_batch(reindex_paths=["main.ts"], remove_paths=[])

    edit()
    assert _trusted(tmp_path) == [("run", "lib.ts")]
    if pending == "modified":
        lib.write_text("function run(){}")
    elif pending == "deleted":
        lib.unlink()
    elif pending == "competitor":
        (tmp_path / "lib.d.ts").touch()
    else:
        copy = lib.rename(tmp_path / "copy.ts")
        try:
            lib.symlink_to(copy)
        except OSError as exc:
            pytest.skip(f"file symlinks unavailable: {exc}")
    edit()
    assert _trusted(tmp_path) == []


def test_import_cache_eviction_and_workspace_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(references, "_MODULE_CACHE_LIMIT", 1)
    monkeypatch.setattr(references, "_imported_modules", OrderedDict())
    source = b"export function run(){} function local(){run()}"
    digest = hash_source(source)
    with patch.object(references, "parse_source", wraps=parse_source) as parse:
        for folder in ("first", "first", "second", "first"):
            result = references._imported_module(tmp_path / folder, "lib.ts", source, digest)
            assert result and "run" in result.exports
            assert not result.calls and not result.imports
            assert len(references._imported_modules) == 1
        assert parse.call_count == 3
