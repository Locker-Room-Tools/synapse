"""Cross-file Rust call evidence, owner boundaries and incremental updates."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from synapse.core.indexing import index_workspace
from synapse.core.watch import WatchWorker, reconcile_workspace
from synapse.core.workspace import db_path


def _calls(root: Path) -> list[tuple[str, str, str]]:
    with closing(sqlite3.connect(db_path(root))) as db:
        return db.execute("""
            SELECT c.qualified_name, t.file_path, t.name FROM relations r
            JOIN symbols c ON c.id = r.from_symbol_id JOIN symbols t ON t.id = r.to_symbol_id
            WHERE r.kind = 'references' AND r.usage_kind = 'invocation'
              AND r.resolution IN ('scoped', 'exact') ORDER BY r.start_line, r.start_byte_col
        """).fetchall()


def test_explicit_module_chains_and_nested_owners(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("mod api; mod outer; fn root() {}")
    (tmp_path / "api.rs").write_text("pub fn target<T>() {}")
    outer = tmp_path / "outer"
    outer.mkdir()
    (outer / "mod.rs").write_text("mod child; fn helper() {}")
    (outer / "child.rs").write_text("""
use crate::{api::target as dispatch, api as svc};
fn caller() {
    fn inner() { dispatch::<u8>(); }
    super::helper();
    super::super::root();
    crate::api::target::<i32>();
    svc::target::<usize>();
}""")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [
        ("caller::inner", "api.rs", "target"),
        ("caller", "outer/mod.rs", "helper"),
        ("caller", "lib.rs", "root"),
        ("caller", "api.rs", "target"),
        ("caller", "api.rs", "target"),
    ]


@pytest.mark.parametrize(
    "body",
    [
        "fn f(run: fn()) { run(); }",
        "fn f() { let r#run = other; run(); }",
        "fn f() { fn run() {} run(); }",
        "fn f() { fn outer() { fn run() {} run(); } }",
        "fn f() { use other::run; run(); }",
        "fn f() { let callback = || run(); }",
        "fn f() { inject!(); run(); }",
        "fn f() { run!(); wrap!(crate::api::run()); }",
        "fn f() { struct svc; svc::run(); }",
        "fn f<svc>() { svc::run(); }",
        "fn f() { mod svc {} svc::run(); }",
        "mod nested { fn f() { run(); } }",
        "#[cfg(unix)] fn f() { run(); }",
        "#[cfg(test)] use other::run; fn f() { run(); }",
        "use other::*; fn f() { run(); }",
        "fn f() { crate::api::run!(); }",
    ],
)
def test_shadow_or_uncertain_dispatch_stays_neutral(tmp_path: Path, body: str) -> None:
    (tmp_path / "lib.rs").write_text("mod api; use crate::{api::run, api as svc}; " + body)
    (tmp_path / "api.rs").write_text("pub fn run() {}")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


@pytest.mark.parametrize(
    "modules",
    [
        "mod caller;",
        "mod caller; #[cfg(unix)] mod api;",
        "mod caller; mod api; #[cfg(test)] mod api;",
        'mod caller; mod api; #[path="caller.rs"] mod alternate;',
        'mod caller; #[cfg_attr(test, path="other.rs")] mod api;',
        "mod caller; mod api {}",
        "#[cfg(test)] mod caller; mod api;",
        "mod caller; use other::api;",
    ],
)
def test_no_guessing_module_layout(tmp_path: Path, modules: str) -> None:
    (tmp_path / "lib.rs").write_text(modules)
    (tmp_path / "caller.rs").write_text("fn f(){ crate::api::run(); }")
    (tmp_path / "api.rs").write_text("pub fn run() {}")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


def test_watch_rechecks_missing_competitors_and_module_changes(tmp_path: Path) -> None:
    root = tmp_path / "lib.rs"
    root.write_text("mod caller; mod api;")
    (tmp_path / "caller.rs").write_text("use crate::api::run as task; fn f(){ task(); }")
    sibling = tmp_path / "api/mod.rs"
    sibling.parent.mkdir()
    api = tmp_path / "api.rs"
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []
    definition = "pub fn run() {}"
    for path, source, expected in [
        (api, definition, True),
        (sibling, definition, False),
        (sibling, None, True),
        (root, "mod caller; #[cfg(test)] mod api;", False),
        (root, "mod caller; mod api;", True),
        (api, "#[cfg(test)] pub fn run() {}", False),
        (api, definition, True),
        (api, None, False),
    ]:
        if source is None:
            path.unlink()
        else:
            path.write_text(source)
        reconcile_workspace(tmp_path)
        actual = _calls(tmp_path)
        assert actual == ([("f", "api.rs", "run")] if expected else [])
        index_workspace(tmp_path, force=True)
        assert actual == _calls(tmp_path)


def test_watch_refuses_changed_unindexed_target(tmp_path: Path) -> None:
    root = tmp_path / "lib.rs"
    source = "mod api; fn f(){ api::run(); }"
    root.write_text(source)
    api = tmp_path / "api.rs"
    api.write_text("pub fn run() {}")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [("f", "api.rs", "run")]
    worker = WatchWorker(tmp_path)
    api.write_text("pub fn run() { /* changed */ }")
    root.write_text(source + "\n")
    worker.apply_batch(reindex_paths=["lib.rs"], remove_paths=[])
    assert _calls(tmp_path) == []
    worker.apply_batch(reindex_paths=["api.rs"], remove_paths=[])
    assert _calls(tmp_path) == [("f", "api.rs", "run")]


def test_unobservable_competitor_prevents_proof(tmp_path: Path) -> None:
    (tmp_path / ".synapseignore").write_text("api/mod.rs\n")
    (tmp_path / "lib.rs").write_text("mod api; fn f(){ api::run(); }")
    (tmp_path / "api.rs").write_text("pub fn run() {}")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


def test_nested_function_does_not_dispatch_to_enclosing_method(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("impl S {fn push(){fn inner(v: &mut Vec<u8>){v.push(0);}}}")
    index_workspace(tmp_path)
    with closing(sqlite3.connect(db_path(tmp_path))) as db:
        assert db.execute("""
            SELECT c.qualified_name, r.resolution, r.to_symbol_id
            FROM relations r JOIN symbols c ON c.id = r.from_symbol_id
            WHERE r.kind = 'references' AND r.to_name = 'push'
        """).fetchall() == [("S::push::inner", "unresolved", None)]
