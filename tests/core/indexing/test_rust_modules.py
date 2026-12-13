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


def test_bare_import_needs_a_declared_child_before_tracking_paths(tmp_path: Path) -> None:
    root = tmp_path / "lib.rs"
    caller = "use api::run; fn f() { run(); }"
    root.write_text(caller)
    api = tmp_path / "api.rs"
    api.write_text("pub fn run() {}")
    index_workspace(tmp_path)

    def dependencies() -> int:
        with closing(sqlite3.connect(db_path(tmp_path))) as db:
            return int(
                db.execute(
                    "SELECT COUNT(*) FROM python_import_facts WHERE kind='dep:path'"
                ).fetchone()[0]
            )

    assert _calls(tmp_path) == []
    assert dependencies() == 0
    worker = WatchWorker(tmp_path)
    root.write_text(caller + " mod api;")
    worker.apply_batch(reindex_paths=["lib.rs"], remove_paths=[])
    assert _calls(tmp_path) == [("f", "api.rs", "run")]
    assert dependencies() > 0
    api.write_text("pub fn changed() {}")
    worker.apply_batch(reindex_paths=["api.rs"], remove_paths=[])
    assert _calls(tmp_path) == []
    root.write_text(caller)
    index_workspace(tmp_path)
    assert dependencies() == 0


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


def test_same_impl_methods_match_receiver_and_owner(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("""
use core::mem::{self, size_of};
struct S<T>(T);
impl<T> S<T> {
    fn direct(&mut self) { self.change(); }
    fn change(&mut self) {}
    fn read(&self) { self.check::<i32>(); }
    fn check<U>(&self) {}
    fn associated() { Self::create(); }
    fn create() {}
    fn own(self) { self.consume(); }
    fn consume(mut self) {}
}
struct Other;
impl Other { fn change(&mut self) {} }
""")
    index_workspace(tmp_path)
    assert [(owner.split("::")[-1], name) for owner, _, name in _calls(tmp_path)] == [
        ("direct", "change"),
        ("read", "check"),
        ("associated", "create"),
        ("own", "consume"),
    ]


@pytest.mark.parametrize(
    "items",
    [
        "impl S { fn f(&self){ self.run(); } fn run(&mut self){} }",
        "impl S { fn f(&self){ self.run(); } fn run(self){} }",
        "impl S { fn f(&self){ self.run(); } fn run(#[cfg(unix)] &self){} }",
        "impl S { fn f(&self){ self.run(); } #[cfg(unix)] fn run(&self){} }",
        "impl S { fn f(&self){ self.run(); } fn run(&self){} fn run(&self){} }",
        "#[cfg(unix)] impl S { fn f(&self){ self.run(); } fn run(&self){} }",
        "impl S { fn f(&self){ self.run(); } } impl S { fn run(&mut self){} }",
        "impl S { fn f(&self){ self.run(); } } #[cfg(test)] impl S { fn run(&self){} }",
        "impl S { fn f(&self){ self.run(); } } impl Trait for S { fn run(&self){} }",
        "impl S { fn run(){} } fn f<S>() { S::run(); }",
        "impl S { fn run(){} } fn f() { struct S; S::run(); }",
        "impl S { fn run(){} } fn f() { type S = Other; S::run(); }",
        "impl S { fn run(){} } fn f() { use other::S; S::run(); }",
        "impl S { fn run(){} } impl S { fn run(){} } fn f() { S::run(); }",
        "enum E { run } impl E { fn run(){} } fn f() { E::run(); }",
        "struct T<A>(A); impl<A> T<A> { fn run(){} } fn f() { T::run(); }",
        "impl S { fn f(&self, x: &S){ x.run(); } fn run(&self){} }",
        "impl S { fn f(self: Box<Self>){ self.run(); } fn run(&self){} }",
        "impl S { fn f(&self){ let g = || self.run(); } fn run(&self){} }",
        "impl S { fn f(&self){ #[cfg(test)] let _ = self.run(); } fn run(&self){} }",
        "impl S { fn f(){ fn g(){ Self::run(); } } fn run(){} }",
        "impl Trait for S { fn f(&self){ self.run(); } fn run(&self){} }",
        "type Alias = S; impl Alias { fn f(&self){ self.run(); } fn run(&self){} }",
    ],
)
def test_no_receiver_or_impl_guess(tmp_path: Path, items: str) -> None:
    (tmp_path / "lib.rs").write_text("struct S; " + items)
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


def test_watch_rechecks_export_chain_and_missing_destinations(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text(
        "mod caller; mod facade; mod api; mod other; pub use facade::dispatch as run;"
    )
    (tmp_path / "caller.rs").write_text("fn f(){ crate::run(); }")
    facade = tmp_path / "facade.rs"
    api = tmp_path / "api.rs"
    other = tmp_path / "other.rs"
    export = "pub use super::api::{work as dispatch};"
    function = "pub fn work() {}"
    facade.write_text(export)
    index_workspace(tmp_path)

    def state() -> tuple[str, str | None, str | None]:
        with closing(sqlite3.connect(db_path(tmp_path))) as db:
            (row,) = db.execute("""
                SELECT r.resolution, r.usage_kind, t.file_path FROM relations r
                LEFT JOIN symbols t ON t.id = r.to_symbol_id
                WHERE r.kind = 'references' AND r.from_file_path = 'caller.rs'
            """).fetchall()
            return row[0], row[1], row[2]

    missing = ("unresolved", None, None)
    hit = ("scoped", "invocation", "api.rs")
    assert state() == missing
    for path, source, expected in [
        (api, function, hit),
        (facade, "#[cfg(test)] " + export, missing),
        (facade, export + " pub use super::other::work as dispatch;", missing),
        (facade, "pub use crate::run as dispatch;", missing),
        (facade, "use super::api::work as dispatch;", missing),
        (facade, export.replace("api", "other"), missing),
        (other, function, ("scoped", "invocation", "other.rs")),
        (other, None, missing),
        (facade, export, hit),
        (api, "pub fn renamed() {}", missing),
        (api, function, hit),
    ]:
        if source is None:
            path.unlink()
        else:
            path.write_text(source)
        reconcile_workspace(tmp_path)
        assert state() == expected
        index_workspace(tmp_path, force=True)
        assert state() == expected


def test_same_named_value_does_not_hide_module(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("""
mod api;
pub use api::{api, work as run};
fn f(){ crate::run(); api(); run(); }
""")
    (tmp_path / "api.rs").write_text("pub fn api() {} pub fn work() {}")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [
        ("f", "api.rs", "work"),
        ("f", "api.rs", "api"),
        ("f", "api.rs", "work"),
    ]


def test_watch_rechecks_self_calls_when_receiver_or_target_changes(tmp_path: Path) -> None:
    root = tmp_path / "lib.rs"

    def write(method: str) -> None:
        root.write_text("struct S; impl S { fn call(&self){ self.run(); } " + method + " }")

    write("")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []
    for method, trusted in [
        ("fn run(&self) {}", True),
        ("fn run(&mut self) {}", False),
        ("#[cfg(test)] fn run(&self) {}", False),
        ("fn run(&self) {}", True),
        ("", False),
    ]:
        write(method)
        reconcile_workspace(tmp_path)
        expected = [("S::call", "lib.rs", "run")] if trusted else []
        assert _calls(tmp_path) == expected
        index_workspace(tmp_path, force=True)
        assert _calls(tmp_path) == expected


def test_split_impls_need_the_same_type_and_bounds(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("""
struct Container<T>(T);
impl<T> Container<T> {
    fn check(&self) { self.run(); self.copy(); self.specialized(); Self::build(); }
}
impl<T> Container<T> { fn run(&self) {} fn build() {} }
impl<T> Container<T> where T: Copy { fn copy(&self) {} }
impl Container<u8> { fn specialized(&self) {} }
""")
    index_workspace(tmp_path)
    assert [name for _, _, name in _calls(tmp_path)] == ["run", "build"]


def test_watch_split_impls_and_qualified_calls(tmp_path: Path) -> None:
    root = tmp_path / "lib.rs"
    caller = "struct S; impl S { fn call(&self){ self.run(); } } fn f(s: &S){ S::run(s); }"
    target = "impl S { fn run(&self) {} }"
    root.write_text(caller)
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []
    for item, trusted in [
        (target, True),
        ("#[cfg(test)] " + target, False),
        (target, True),
        (target + " #[cfg(test)] " + target, False),
        ("impl Trait for S { fn run(&self) {} }", False),
        (target, True),
        ("", False),
    ]:
        root.write_text(caller + item)
        reconcile_workspace(tmp_path)
        expected = [("S::call", "lib.rs", "run"), ("f", "lib.rs", "run")] if trusted else []
        assert _calls(tmp_path) == expected
        index_workspace(tmp_path, force=True)
        assert _calls(tmp_path) == expected


def test_watch_module_alias_prefixes(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("mod caller; mod facade; pub mod api; pub mod other;")
    (tmp_path / "caller.rs").write_text("""
use crate::facade::service::{self as svc};
fn f(){ svc::run(); crate::facade::service::run(); }
""")
    facade = tmp_path / "facade.rs"
    export = "pub use crate::api::{self as service};"
    facade.write_text(export)
    api = tmp_path / "api.rs"
    other = tmp_path / "other.rs"
    definition = "pub fn run() {}"
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []
    for path, content, expected in [
        (api, definition, "api.rs"),
        (facade, "#[cfg(unix)] " + export, None),
        (facade, "pub use self::service as service;", None),
        (facade, export + " pub use super::other as service;", None),
        (facade, "pub use super::other as service;", None),
        (other, definition, "other.rs"),
        (other, "", None),
        (facade, export, "api.rs"),
    ]:
        path.write_text(content)
        reconcile_workspace(tmp_path)
        actual = _calls(tmp_path)
        assert actual == ([("f", expected, "run")] * 2 if expected else [])
        index_workspace(tmp_path, force=True)
        assert _calls(tmp_path) == actual


def test_root_alias_and_grouped_self_namespaces(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("""
mod api;
use api as svc;
use crate::api::other::{self as alias};
fn f(){ svc::run(); alias(); }
""")
    (tmp_path / "api.rs").write_text("pub fn other() {} pub fn run() {}")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [("f", "api.rs", "run")]


def test_watch_imported_struct_and_alias_changes(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("mod api; mod facade; mod caller;")
    (tmp_path / "caller.rs").write_text("""
use crate::facade::{Entry as E};
fn direct(){ crate::api::Item::new(); }
fn alias(){ E::new(); }
""")
    facade = tmp_path / "facade.rs"
    export = "pub use crate::api::Item as Entry;"
    facade.write_text(export)
    api = tmp_path / "api.rs"
    definition = "pub struct Item; impl Item { pub(crate) fn new() {} }"
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []
    for path, content, count in [
        (api, definition, 2),
        (api, definition.replace("pub(crate)", ""), 0),
        (api, definition.replace("pub(crate)", "pub"), 2),
        (api, definition + " #[cfg(test)] impl Item { pub fn new() {} }", 0),
        (api, "pub struct Item<T>(T); impl Item<u8> { pub fn new() {} }", 0),
        (api, definition, 2),
        (facade, export + " #[cfg(test)] pub use other::Item as Entry;", 1),
        (facade, "pub type Entry = crate::api::Item;", 1),
        (facade, export, 2),
        (api, "", 0),
    ]:
        path.write_text(content)
        reconcile_workspace(tmp_path)
        expected = [("direct", "api.rs", "new"), ("alias", "api.rs", "new")][:count]
        assert _calls(tmp_path) == expected
        index_workspace(tmp_path, force=True)
        assert _calls(tmp_path) == expected


def test_imported_struct_needs_an_unambiguous_name(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("""
mod api;
use crate::api::{Item, View};
fn shadow<Item>() { Item::new(); }
fn local() { struct Item; Item::new(); }
fn injected() { debug_assert!(true); Item::new(); }
fn view() { View::new(); }
""")
    (tmp_path / "api.rs").write_text("""
pub struct Item; impl Item { pub fn new() {} }
pub struct View<'a>(&'a str);
impl<'a> View<'a> { pub fn new() {} }
#[cfg(test)] impl View<'static> { pub fn new() {} }
""")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


def test_watch_value_field_calls_follow_type_and_receiver_edits(tmp_path: Path) -> None:
    caller = tmp_path / "lib.rs"
    source = """
mod api; mod facade;
use crate::facade::Item as Entry;
struct Holder { item: Entry }
impl Holder { fn run(self) { self.item.take(); } }
"""
    caller.write_text(source)
    facade = tmp_path / "facade.rs"
    export = "pub use crate::api::Value as Item;"
    facade.write_text(export)
    api = tmp_path / "api.rs"
    definition = "pub struct Value; impl Value { pub(crate) fn take(self) {} }"
    api.write_text(definition)
    index_workspace(tmp_path)
    hit = [("Holder::run", "api.rs", "take")]
    assert _calls(tmp_path) == hit
    for path, content, expected in [
        (api, definition.replace("(self)", "(&self)"), []),
        (api, definition.replace("(self)", "()"), []),
        (api, definition.replace("pub(crate)", ""), []),
        (api, definition.replace("(self)", "(mut self)"), hit),
        (facade, export + " #[cfg(test)] pub use other::Value as Item;", []),
        (facade, "pub type Item = crate::api::Value;", []),
        (facade, export, hit),
        (caller, source.replace("item: Entry", "item: &'static Entry"), []),
        (caller, source.replace("item: Entry", "item: crate::api::Value"), hit),
        (caller, source.replace("item: Entry", "#[cfg(test)] item: Entry"), []),
        (caller, source, hit),
    ]:
        path.write_text(content)
        reconcile_workspace(tmp_path)
        assert _calls(tmp_path) == expected
        index_workspace(tmp_path, force=True)
        assert _calls(tmp_path) == expected


def test_field_dispatch_rejects_shadowed_types_and_free_functions(tmp_path: Path) -> None:
    (tmp_path / "lib.rs").write_text("""
mod api; mod other;
use crate::api::Value;
struct Holder<Value> { item: Value }
impl<Value> Holder<Value> { fn generic(self) { self.item.take(); } }
struct Wrapper { item: Value }
trait Run { fn run(self); }
impl<Wrapper> Run for Wrapper { fn run(self) { self.item.take(); } }
struct Other { item: other }
impl Other { fn local(self) { self.item.take(); } }
""")
    (tmp_path / "api.rs").write_text("pub struct Value; impl Value { pub fn take(self) {} }")
    (tmp_path / "other.rs").write_text("pub fn take() {}")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []
