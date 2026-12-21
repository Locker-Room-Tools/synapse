"""Offline compiler controls for the Rust graph audit."""

import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from research.engine.rust50 import check, compare, extract, predictions

pytestmark = pytest.mark.skipif(
    not shutil.which("rustc")
    or not subprocess.check_output(["rustc", "--version"]).startswith(b"rustc 1.92."),
    reason="Audit parses the rustc 1.92 dump format",
)


def fixture(root: Path, source: str) -> None:
    (root / "Cargo.toml").write_text('[package]\nname="sample"\nversion="0.0.1"\nedition="2021"')
    (root / "src").mkdir()
    (root / "src/lib.rs").write_bytes(source.replace("\n", "\r\n").encode())


def test_compiler_and_reverse_join(tmp_path: Path) -> None:
    source = """\ufeff#![allow(dead_code)]
mod other;
fn plain() {} fn next() { let _ = "é"; plain(); }
/// Doc
#[inline]
fn marked() { plain(); }
fn indirect(plain: fn()) { plain(); }
fn use_other() { other::work::<u8>(); other::A.work(); u8::default(); }
#[cfg(test)] mod inactive { fn hidden() {} fn run() { hidden(); } }
"""
    fixture(tmp_path, source)
    (tmp_path / "src/other.rs").write_text(
        "pub fn work<T>() {} pub struct A; impl A { pub fn work(&self) {} }"
    )
    manifest = check(tmp_path, [])
    rows = predictions(tmp_path, manifest)
    items = list(compare(manifest, rows))
    plain = "src/lib.rs", 3, source.splitlines()[2].encode().rindex(b"plain") + 1
    assert {i["site"]: i["status"] for i in items}[plain] == "trusted-hit"
    assert [i["status"] for i in items if i["site"][1] == 6] == ["trusted-prefix"]
    assert {i["binding"] for i in items if i["scope"] == "cross"} == {"function", "method"}
    assert {i["binding"] for i in items if i["scope"] == "control"} == {"indirect", "external"}
    assert [i["site"][1] for i in items if i["scope"] == "extra"] == [9]
    assert all(not i["status"].startswith("trusted") for i in items if i["scope"] == "control")

    call = manifest.calls[plain]
    assert call.caller and call.target
    for changed in (
        replace(call, caller=replace(call.caller, offset=call.caller.offset + 1)),
        replace(call, target=replace(call.target, end=call.target.end - 1)),
        replace(call, target=replace(call.target, path="src/other.rs")),
    ):
        manifest.calls[plain] = changed
        assert next(i for i in compare(manifest, rows) if i["site"] == plain)["status"] == (
            "trusted-miss"
        )
    del manifest.calls[plain]
    manifest.calls["src/lib.rs", 3, plain[2] + 1] = call
    assert {i["status"] for i in compare(manifest, rows) if i["site"][1] == 3} == {
        "missing",
        "extra",
    }


def test_duplicate_compiler_site(tmp_path: Path) -> None:
    hir, thir = tmp_path / "hir", tmp_path / "thir"
    hir.write_text(
        "DefId(0:1 ~ x::f) => OwnerNodes {\n"
        "                kind: Fn {\n                span: src.rs:1:1: 1:15 (#0),\n"
    )
    thir.write_text(
        "DefId(0:1 ~ x::f):\n"
        + "kind: Call {\nty: FnDef(\nDefId(0:1 ~ x::f),\nfrom_hir_call: true,\n"
        "fn_span: src.rs:1:10: 1:13 (#0),\n" * 2
    )
    with pytest.raises(ValueError, match="Duplicate compiler site"):
        extract({"src.rs": b"fn f() { f() }"}, hir, thir)
    ambiguous: set[tuple[str, int, int]] = set()
    result = extract({"src.rs": b"fn f() { f() }"}, hir, thir, ambiguous=ambiguous)
    assert ambiguous == {("src.rs", 1, 10)} and not result.calls


def test_compile_errors_are_fatal(tmp_path: Path) -> None:
    fixture(tmp_path, "pub fn run() { missing(); }")
    with pytest.raises(subprocess.CalledProcessError):
        check(tmp_path, [])


def test_module_aliases_nested_ownership_and_build_switch(tmp_path: Path) -> None:
    fixture(tmp_path, "#![allow(dead_code)]\nmod api; mod alternate; mod caller;")
    (tmp_path / "src/api.rs").write_text("pub fn hit() {}")
    (tmp_path / "src/alternate.rs").write_text("pub fn hit() {}")
    (tmp_path / "src/caller.rs").write_text(
        """use crate::api::hit as run;
#[cfg(feature = "alt")] use crate::alternate::hit as choose;
#[cfg(not(feature = "alt"))] use crate::api::hit as choose;
fn entry() {
    fn inner() { run(); }
    super::api::hit();
    crate::api::hit();
    choose();
}
fn shadow(run: fn()) { run(); }
fn local() { fn run() {} run(); }
"""
    )
    for flags, selected in [([], "api"), (["alt"], "alternate")]:
        data = check(tmp_path, flags)
        rows = list(compare(data, predictions(tmp_path, data)))
        assert all(row["scope"] != "extra" for row in rows)
        by_line = {row["site"][1]: row for row in rows}
        assert by_line[8]["target"]["path"] == f"src/{selected}.rs"
        assert by_line[5]["caller"]["name"] == "inner"
        assert by_line[10]["binding"] == "indirect"
        assert by_line[11]["scope"] == "same"
        assert {
            k: v["status"] for k, v in by_line.items() if v["status"].startswith("trusted")
        } == {
            5: "trusted-hit",
            6: "trusted-hit",
            7: "trusted-hit",
        }


def test_inherent_dispatch_and_exports_under_both_builds(tmp_path: Path) -> None:
    fixture(
        tmp_path,
        """#![allow(dead_code)]
mod api; mod alternate; mod facade;
use crate::facade::{dispatch as go, select};
fn caller() {
    go();
    select();
}
fn shadow(go: fn()) { go(); }

struct S;
trait First { fn pick(&self); }
impl First for S { fn pick(&self) {} }
impl S {
    fn pick(&mut self) {}
    fn read(&self) {}
    fn create() {}
    fn check(&self) {
        self.pick();
        self.read();
        Self::create();
    }
    #[cfg(feature="alt")] fn change(&self) {}
    #[cfg(not(feature="alt"))] fn change(&self) {}
    fn conditional(&self) { self.change(); #[cfg(test)] let _ = self.read(); }
}
type Alias = S;
impl Alias { fn local(&self) {} fn by_alias(&self) { self.local(); } }
""",
    )
    (tmp_path / "src/api.rs").write_text("pub fn hit() {}")
    (tmp_path / "src/alternate.rs").write_text("pub fn hit() {}")
    (tmp_path / "src/facade.rs").write_text(
        """pub use super::api::hit as dispatch;
#[cfg(feature="alt")] pub use crate::alternate::hit as select;
#[cfg(not(feature="alt"))] pub use crate::api::hit as select;
"""
    )
    for flags, selected, definition in [([], "api", 23), (["alt"], "alternate", 22)]:
        data = check(tmp_path, flags)
        rows = list(compare(data, predictions(tmp_path, data)))
        assert all(row["scope"] != "extra" for row in rows)
        by_line = {r["site"][1]: r for r in rows}
        assert by_line[5]["target"]["path"] == "src/api.rs"
        assert by_line[6]["target"]["path"] == f"src/{selected}.rs"
        assert by_line[8]["binding"] == "indirect"
        source = (tmp_path / "src/lib.rs").read_bytes().splitlines(keepends=True)
        for site, line in [(18, 11), (24, definition), (27, 27)]:
            offset = by_line[site]["target"]["offset"]
            start = sum(map(len, source[: line - 1]))
            assert start <= offset < start + len(source[line - 1])
        assert {
            k: v["status"] for k, v in by_line.items() if v["status"].startswith("trusted")
        } == {5: "trusted-hit", 19: "trusted-hit", 20: "trusted-hit"}


def test_split_impl_and_module_prefix_under_both_builds(tmp_path: Path) -> None:
    fixture(
        tmp_path,
        """#![allow(dead_code)]
pub mod api; pub mod other; mod facade;
use crate::facade::stable::{self as svc};
struct S;
trait First { fn pick(&self); }
impl First for S { fn pick(&self) {} }
impl S {
    fn check(&self) {
        self.pick();
        self.read();
        Self::make();
        self.choose();
    }
}
impl S { fn pick(&mut self) {} fn read(&self) {} fn make() {} }
#[cfg(feature="alt")] impl S { fn choose(&self) {} }
#[cfg(not(feature="alt"))] impl S { fn choose(&self) {} }
fn entry() {
    S::make();
    svc::run();
    facade::switch::run();
}
fn shadow() {
    use crate::api::S;
    S::make();
}
""",
    )
    (tmp_path / "src/api.rs").write_text(
        "pub fn run() {} pub struct S; impl S { pub fn make() {} }"
    )
    (tmp_path / "src/other.rs").write_text("pub fn run() {}")
    (tmp_path / "src/facade.rs").write_text(
        """pub use super::api::{self as stable};
#[cfg(feature="alt")] pub use crate::other as switch;
#[cfg(not(feature="alt"))] pub use crate::api as switch;
"""
    )
    source = (tmp_path / "src/lib.rs").read_bytes()
    for flags, selected, definition in [([], "api", 17), (["alt"], "other", 16)]:
        data = check(tmp_path, flags)
        rows = list(compare(data, predictions(tmp_path, data)))
        assert all(row["scope"] != "extra" for row in rows)
        by_line = {r["site"][1]: r for r in rows}
        assert by_line[20]["target"]["path"] == "src/api.rs"
        assert by_line[21]["target"]["path"] == f"src/{selected}.rs"
        assert by_line[25]["target"]["path"] == "src/api.rs"
        for site, line in [(9, 5), (12, definition)]:
            assert source[: by_line[site]["target"]["offset"]].count(b"\n") + 1 == line
        assert {
            k: v["status"] for k, v in by_line.items() if v["status"].startswith("trusted")
        } == {10: "trusted-hit", 11: "trusted-hit", 19: "trusted-hit", 20: "trusted-hit"}


def test_imported_struct_and_trait_precedence_under_both_builds(tmp_path: Path) -> None:
    fixture(
        tmp_path,
        """#![allow(dead_code)]
mod api; mod facade;
use crate::facade::{Item, View as Borrowed};
trait Build { fn new(); fn hidden(); fn inspect(self); }
impl Build for Item { fn new() {} fn hidden() {} fn inspect(self) {} }
struct Holder { item: Item }
impl Holder {
    fn run(self) {
        Item::new();
        crate::api::Entry::new();
        Borrowed::new();
        Item::hidden();
        self.item.inspect();
        Item::switch();
    }
}
""",
    )
    (tmp_path / "src/facade.rs").write_text("pub use crate::api::{Entry as Item, View};")
    api = tmp_path / "src/api.rs"
    api.write_text(
        """pub struct Entry;
impl Entry {
    pub(crate) fn new() {}
    fn hidden() {}
    pub fn inspect(&self) {}
    #[cfg(feature="alt")] pub fn switch() {}
    #[cfg(not(feature="alt"))] pub fn switch() {}
}
pub struct View<'a>(&'a str);
impl<'a> View<'a> { pub fn new() {} }
"""
    )
    for flags, selected in [([], 7), (["alt"], 6)]:
        data = check(tmp_path, flags)
        rows = list(compare(data, predictions(tmp_path, data)))
        assert all(row["scope"] != "extra" for row in rows)
        by_line = {r["site"][1]: r for r in rows}
        assert set(by_line) == set(range(9, 15))
        assert [by_line[i]["target"]["path"] for i in (12, 13)] == ["src/lib.rs"] * 2
        assert api.read_bytes()[: by_line[14]["target"]["offset"]].count(b"\n") + 1 == selected
        assert {
            k: v["status"] for k, v in by_line.items() if v["status"].startswith("trusted")
        } == {9: "trusted-hit", 10: "trusted-hit", 11: "trusted-hit"}


def test_field_type_and_trait_dispatch_under_both_builds(tmp_path: Path) -> None:
    fixture(
        tmp_path,
        """#![allow(dead_code)]
mod api;
use crate::api::Value as Item;
trait Take { fn take(self); }
impl<'a> Take for Item<'a> { fn take(self) {} }
struct Holder<'a> { item: Item<'a> }
impl<'a> Take for Holder<'a> { fn take(self) { self.item.take(); } }
struct Conditional {
    #[cfg(feature="alt")] item: Item<'static>,
    #[cfg(not(feature="alt"))] item: Other,
}
struct Other;
impl Other { fn take(self) {} }
impl Conditional { fn run(self) { self.item.take(); } }
""",
    )
    (tmp_path / "src/api.rs").write_text(
        "pub struct Value<'a>(&'a str); impl<'a> Value<'a> { pub fn take(self) {} }"
    )
    for flags, selected in [([], "src/lib.rs"), (["alt"], "src/api.rs")]:
        data = check(tmp_path, flags)
        rows = list(compare(data, predictions(tmp_path, data)))
        assert len(rows) == 2
        by_line = {r["site"][1]: r for r in rows}
        assert by_line[7]["target"]["path"] == "src/api.rs"
        assert by_line[7]["status"] == "trusted-hit"
        assert by_line[14]["target"]["path"] == selected
        assert not by_line[14]["status"].startswith("trusted")
