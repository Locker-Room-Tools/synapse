"""Controls for the offline typed receiver probes."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from research.navigation.receivers58 import proposals
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_file_path


def selected(tmp_path: Path, language: str, files: dict[str, str]) -> list[tuple[int, str]]:
    root = tmp_path / "source"
    root.mkdir()
    for path, source in files.items():
        (root / path).write_text(source)
    with pytest.MonkeyPatch.context() as env:
        env.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
        env.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
        assert not index_workspace(root, force=True).failed_files
        with closing(sqlite3.connect(db_file_path(root))) as db:
            db.row_factory = sqlite3.Row
            return [
                (line, t["qualified_name"])
                for (_, line, _), (_, t) in proposals(root, db, language).items()
            ]


def test_go_package_function_result(tmp_path: Path) -> None:
    source = """package p
type A int
type Other int
func (A) Run() {}
func (Other) Run() {}
func Make() A { return 1 }
func Pair() (A, Other) { return 1, 2 }
func Caller(){ Make().Run() }
func Shadow(Make func() Other) { Make().Run() }
func Multi(){ Pair().Run() }
"""
    assert selected(tmp_path, "go", {"main.go": source}) == [(8, "p.A.Run")]


def test_rust_chain_requires_unique_declared_types_and_caller(tmp_path: Path) -> None:
    source = """mod inner;
use inner::A;
struct B<T> { a: A<T> }
struct C<'a> { b: &'a mut B<u8> }
impl C<'_> {
    fn execute(&mut self) {
        self.b.a.run();
        let _later = || self.b.a.run();
    }
}
struct Generic<A> { a: A }
impl<A> Generic<A> { fn test(&self) { self.a.run() } }
"""
    inner = """pub struct A<T>(pub T);
impl<T> A<T> { pub fn run(&mut self) {} }
"""
    assert selected(tmp_path, "rust", {"lib.rs": source, "inner.rs": inner}) == [(7, "A<T>::run")]


def test_rust_trait_can_win_before_mutable_inherent_method(tmp_path: Path) -> None:
    source = """struct A;
impl A { fn run(&mut self) -> u8 { 1 } }
trait Trait { fn run(&self) -> u8; }
impl Trait for A { fn run(&self) -> u8 { 2 } }
struct B { a: A }
impl B { fn execute(&mut self) -> u8 { self.a.run() } }
fn main() {
    let mut b = B { a: A };
    assert_eq!(b.execute(), 2);
    assert_eq!(A::run(&mut b.a), 1);
}
"""
    assert selected(tmp_path, "rust", {"main.rs": source}) == []


def test_rust_conflicting_field_type_names_are_skipped(tmp_path: Path) -> None:
    caller = """mod a;
mod b;
use a::Item;
struct Holder { item: Item }
impl Holder { fn execute(&self) { self.item.run(); } }
"""
    duplicate = """pub struct Item;
impl Item { pub fn run(&self) {} }
"""
    assert (
        selected(tmp_path, "rust", {"lib.rs": caller, "a.rs": duplicate, "b.rs": duplicate}) == []
    )


@pytest.mark.parametrize(
    ("path", "tag"),
    [("override.go", "//go:build extra\n\n"), ("override_linux.go", ""), ("override_test.go", "")],
)
def test_go_conditional_override_cannot_prove_a_method(tmp_path: Path, path: str, tag: str) -> None:
    main = """package main
type Base struct{}
func (Base) Run() int { return 1 }
type A struct{ Base }
func Make() A { return A{} }
func Caller() int { return Make().Run() }
func main() { println(Caller()) }
"""
    override = tag + "package main\nfunc (A) Run() int { return 2 }\n"
    assert selected(tmp_path, "go", {"main.go": main, path: override}) == []
