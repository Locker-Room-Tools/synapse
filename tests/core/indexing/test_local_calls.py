"""Go receiver and Rust impl names, call evidence and incremental invalidation."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from synapse.core.index import SymbolIndex
from synapse.core.indexing import extract_references, index_workspace, parse_file, parse_source
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.watch import WatchWorker, reconcile_workspace
from synapse.core.workspace import db_path


def test_go_receiver_base_and_package_qualify_out_of_line_methods(tmp_path: Path) -> None:
    source = b"""package codec
type (
    First[T any] struct { X int }
    Second int
    Alias = Second
    Writer interface { Write() }
)
func (f *First[T]) Write() {}
func (Second) Write() {}
func (v (*Second)) Read() {}
"""
    symbols = parse_source(tmp_path / "main.go", "go", source).symbols
    names = {s.qualified_name: s for s in symbols}
    assert len(symbols) == len(names)
    assert set(names) == {
        "codec",
        "codec.First",
        "codec.First.X",
        "codec.Second",
        "codec.Alias",
        "codec.Writer",
        "codec.Writer.Write",
        "codec.First.Write",
        "codec.Second.Write",
        "codec.Second.Read",
    }
    assert names["codec.First.Write"].name == "Write"
    assert names["codec.First.Write"].container_id == names["codec"].id
    assert names["codec.First.X"].container_id == names["codec.First"].id


def test_rust_impl_owners_include_trait_and_preserve_module(tmp_path: Path) -> None:
    source = b"""mod nested {
    trait Build { fn new(); fn fallback() {} }
    impl<T> Box<T> { fn new() {} }
    impl<T> Build for Box<T> { fn new() {} }
    impl<T> api::Build<T> for &mut Box<T> {
        fn new() {}
        type Output = T;
        const SIZE: usize = 0;
    }
}"""
    symbols = parse_source(tmp_path / "lib.rs", "rust", source).symbols
    names = {s.qualified_name: s for s in symbols}
    assert len(symbols) == len(names)
    assert set(names) == {
        "nested",
        "nested::Build",
        "nested::Build::new",
        "nested::Build::fallback",
        "nested::Box<T>::new",
        "nested::<Box<T> as Build>::new",
        "nested::<&mut Box<T> as api::Build<T>>::new",
        "nested::<&mut Box<T> as api::Build<T>>::Output",
        "nested::<&mut Box<T> as api::Build<T>>::SIZE",
    }
    assert names["nested::Box<T>::new"].container_id == names["nested"].id
    assert names["nested::Build::fallback"].container_id == names["nested::Build"].id


@pytest.mark.parametrize(
    ("language", "filename", "source", "expected"),
    [
        (
            "go",
            "main.go",
            """package p
func sink() {}
func (s Server) start() { sink(); s.sink() }
func (s Server) sink() {}
""",
            "p.sink",
        ),
        (
            "rust",
            "lib.rs",
            """fn sink() {}
mod nested {
    fn sink<T>() {}
    impl Server { fn start() { sink::<u32>(); Other::sink::<u32>(); } }
}
""",
            "nested::sink",
        ),
    ],
)
def test_only_same_scope_function_is_called(
    tmp_path: Path, language: str, filename: str, source: str, expected: str
) -> None:
    file = tmp_path / filename
    file.write_text(source)
    parsed = parse_source(file, language, file.read_bytes(), tmp_path)
    assert parsed.symbols == parse_file(file, language, tmp_path)
    assert parsed.references == extract_references(file, language, parsed.symbols, tmp_path)
    assert [(r.name, r.usage_kind) for r in parsed.references] == [
        ("sink", "invocation"),
        ("sink", None),
    ]
    index_workspace(tmp_path)
    by_name = {s.qualified_name: s.id for s in parsed.symbols}
    start = next(s.id for s in parsed.symbols if s.name == "start")
    index = SymbolIndex(db_path(tmp_path))
    for target, symbol_id in by_name.items():
        if target is None or not target.endswith("sink"):
            continue
        request = InspectRequest((start, symbol_id), mode="path")
        data = json.loads(inspect_symbols(index, request, workspace_root=tmp_path))
        assert data["status"] == ("found" if target == expected else "not-found")


@pytest.mark.parametrize(
    "caller",
    [
        "func start(sink func()) { sink() }",
        "func start() (sink func()) { sink(); return }",
        "func start[sink any](v int) { sink(v) }",
        "func (sink Service) start() { sink() }",
        "func (s Service[sink]) start() { sink(v) }",
        "func start() { var sink func(); sink() }",
        "func start() { type sink int; sink(0) }",
        "func start() { _, sink := pair(); sink() }",
        "func start() { for _, sink := range list { sink() } }",
        "func start() { select { case sink := <-ch: sink() } }",
        "func start() { switch sink := v.(type) { case func(): sink() } }",
        "func start() { f := func() { sink() }; f() }",
        "func start() { other.sink() }",
    ],
)
def test_go_indirect_or_shadowed_call_is_neutral(tmp_path: Path, caller: str) -> None:
    source = f"package p\nfunc sink() {{}}\n{caller}\n"
    refs = parse_source(tmp_path / "main.go", "go", source.encode()).references
    assert [r.usage_kind for r in refs if r.name == "sink"] == [None]


@pytest.mark.parametrize(
    "caller",
    [
        "fn start(sink: fn()) { sink(); }",
        "fn start<const sink: usize>() { sink(); }",
        "fn start() { let (a, sink) = pair(); sink(); }",
        "fn start() { let r#sink = other; sink(); }",
        "fn start() { let sink = other; r#sink(); }",
        "fn start() { if let Some(sink) = f { sink(); } }",
        "fn start() { for sink in items { sink(); } }",
        "fn start() { match f { Some(sink) => sink(), _ => () } }",
        "fn start() { let run = || sink(); }",
        "fn start() { fn inner() { sink(); } }",
        "fn start() { fn sink() {} sink(); }",
        "fn start() { struct sink(i32); sink(0); }",
        "fn start() { use other::run as sink; sink(); }",
        "fn start() { use other::*; sink(); }",
        "fn start() { bind!(); sink(); }",
        "fn start() { other.sink::<u32>(); }",
        "fn start() { sink!(); }",
        "mod other { fn start() { sink(); } }",
    ],
)
def test_rust_indirect_or_shadowed_call_is_neutral(tmp_path: Path, caller: str) -> None:
    source = f"fn sink() {{}}\n{caller}\n"
    refs = parse_source(tmp_path / "lib.rs", "rust", source.encode()).references
    assert [r.usage_kind for r in refs if r.name.removeprefix("r#") == "sink"] == [None]


@pytest.mark.parametrize(
    ("filename", "source", "expected"),
    [
        (
            "main.go",
            """package p
type T int
type S struct { len int }
func (s S) encode() { len(b); T(0); S{}; int(x) }
""",
            ["len", "T", "S", "int"],
        ),
        (
            "lib.rs",
            """struct Wrapper(u8);
impl Wrapper { fn new() { Vec::new(); Wrapper(0); Some(0); Point {}; log!(); } }
impl Other { fn new() {} }
""",
            ["new", "Wrapper", "Some", "Point", "log"],
        ),
        ("lib.rs", "#[cfg(test)] fn sink() {} fn start() { sink(); }", ["sink"]),
        (
            "main.go",
            'package p\nimport . "other"\nfunc sink() {}\nfunc start(){sink()}\n',
            ["sink"],
        ),
    ],
)
def test_no_fallback_to_enclosing_member(
    tmp_path: Path, filename: str, source: str, expected: list[str]
) -> None:
    (tmp_path / filename).write_text(source)
    index_workspace(tmp_path)
    with closing(sqlite3.connect(db_path(tmp_path))) as db:
        rows = db.execute(
            "SELECT to_name, usage_kind, resolution FROM relations "
            "WHERE kind='references' ORDER BY start_line, start_byte_col"
        ).fetchall()
    assert [r[0] for r in rows] == expected
    assert all(r[1] is None and r[2] not in ("scoped", "exact") for r in rows)


@pytest.mark.parametrize(
    ("filename", "base", "shadow", "definition", "other"),
    [
        (
            "main.go",
            "package p\nfunc start(){sink()}\n",
            "package p\nfunc start(sink func()){sink()}\n",
            "func sink(){}\n",
            "//go:build windows\n\npackage p\nfunc sink(){}\n",
        ),
        (
            "lib.rs",
            "fn start(){sink();}",
            "fn start(sink: fn()){sink();}",
            "fn sink(){}",
            "fn sink(){}",
        ),
    ],
)
def test_watch_updates_local_proof_without_retargeting_another_file(
    tmp_path: Path, filename: str, base: str, shadow: str, definition: str, other: str
) -> None:
    caller = tmp_path / filename
    caller.write_text(base + definition)
    (tmp_path / ("other_" + filename)).write_text(other)
    (tmp_path / "subpackage").mkdir()
    (tmp_path / "subpackage" / filename).write_text(other)
    index_workspace(tmp_path)

    def verify(expected: bool) -> None:
        with closing(sqlite3.connect(db_path(tmp_path))) as db:
            rows = db.execute(
                "SELECT s.file_path, r.resolution FROM relations r "
                "LEFT JOIN symbols s ON s.id=r.to_symbol_id WHERE r.usage_kind='invocation'"
            ).fetchall()
        assert rows == ([(filename, "scoped")] if expected else [])

    verify(True)
    for contents in (shadow + definition, base, base + definition + definition, base + definition):
        caller.write_text(contents)
        reconcile_workspace(tmp_path)
        verify(contents == base + definition)


@pytest.mark.parametrize("package", ["", "package _\n", "package p\npackage q\n"])
def test_go_requires_one_package(tmp_path: Path, package: str) -> None:
    source = package + "func sink(){}\nfunc start(){sink()}\n"
    refs = parse_source(tmp_path / "main.go", "go", source.encode()).references
    assert [r.usage_kind for r in refs] == [None]


@pytest.mark.parametrize(
    ("filename", "shadow", "direct", "other"),
    [
        (
            "main.go",
            "package p\nfunc start(sink func()){sink()}\nfunc sink(){}\n",
            "package p\nfunc start(){sink()}\nfunc sink(){}\n",
            "package q\nfunc sink(){}\n",
        ),
        (
            "main.c",
            "int sink(void){return 1;} int start(int (*sink)(void)){return sink();}",
            "int sink(void){return 1;} int start(void){return sink();}",
            "int sink(void){return 2;}",
        ),
        (
            "lib.rs",
            "fn start(sink: fn()){sink();} fn sink(){}",
            "fn start(){sink();} fn sink(){}",
            "fn sink(){}",
        ),
    ],
)
def test_watch_waits_for_matching_same_file_snapshot(
    tmp_path: Path, filename: str, shadow: str, direct: str, other: str
) -> None:
    caller = tmp_path / filename
    sibling = tmp_path / ("other_" + filename)
    caller.write_text(shadow)
    sibling.write_text(other)
    index_workspace(tmp_path)
    worker = WatchWorker(tmp_path)
    caller.write_text(direct)
    sibling.write_text("\n" + other)
    for path, expected in ((sibling, None), (caller, "invocation")):
        worker.apply_batch(reindex_paths=[path.name], remove_paths=[])
        with closing(sqlite3.connect(db_path(tmp_path))) as db:
            assert db.execute(
                "SELECT usage_kind FROM relations WHERE kind='references' AND to_name='sink'"
            ).fetchall() == [(expected,)]


def test_rust_signature_preserves_docs_and_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "crate"
    root.mkdir()
    path = root / "lib.rs"
    source = """/// Documentation
#[inline]
// Another comment
pub async fn read() {}

#[cfg(unix)] pub struct Reader;
impl Reader {
    /** Lookup */ pub fn lookup(&self) {}
}
trait Sink {
    /// Write a record
    fn write(&self);
}
"""
    data = source.encode("utf-8")
    path.write_bytes(data)
    parsed = parse_source(path, "rust", data, workspace_root=root)
    assert parsed.symbols == parse_file(path, "rust", workspace_root=root)
    by_name = {s.name: s for s in parsed.symbols}
    read = by_name["read"]
    assert (read.start_byte, read.start_line, read.signature) == (0, 1, "pub async fn read() {}")
    assert by_name["Reader"].signature == "pub struct Reader;"
    assert by_name["lookup"].signature == "pub fn lookup(&self) {}"
    assert by_name["write"].signature == "fn write(&self);"
    index_workspace(root, force=True)
    response = inspect_symbols(
        SymbolIndex(db_path(root)), InspectRequest((read.id,)), workspace_root=root
    )
    (item,) = json.loads(response)["symbols"]
    assert item["sig"] == read.signature
    assert item["src"]["text"].startswith("/// Documentation\n#[inline]")


@pytest.mark.parametrize(
    ("attrs", "proven"),
    [
        ("#[inline]", True),
        ("#[inline(always)]", True),
        ("#[inline(never)]", True),
        ("#[inline] #[cfg(test)]", False),
        ("#[cfg(test)] #[inline]", False),
        ("#[cfg_attr(test, inline)]", False),
        ("#[custom::inline]", False),
    ],
)
@pytest.mark.parametrize("on_target", [False, True])
def test_rust_inline_hints_do_not_mask_other_attributes(
    tmp_path: Path, attrs: str, proven: bool, on_target: bool
) -> None:
    caller = "fn start() { sink(); }"
    target = "fn sink() {}"
    source = f"{caller}\n{attrs}\n{target}" if on_target else f"{attrs}\n{caller}\n{target}"
    parsed = parse_source(tmp_path / "lib.rs", "rust", source.encode())
    (site,) = [r for r in parsed.references if r.name == "sink"]
    assert site.usage_kind == ("invocation" if proven else None)
    assert (site.local_target_id is not None) == proven


def test_rust_shadow_filter_preserves_independent_targets_and_normalized_names(
    tmp_path: Path,
) -> None:
    source = """fn café() {}
fn send() {}
fn first() {
    let (other, cafe\u0301) = pair();
    café();
    send();
}
fn second() {
    let r#send = other;
    café();
    send();
}
"""
    parsed = parse_source(tmp_path / "main.rs", "rust", source.encode())
    assert [(ref.name, ref.usage_kind) for ref in parsed.references] == [
        ("pair", None),
        ("café", None),
        ("send", "invocation"),
        ("café", "invocation"),
        ("send", None),
    ]


def test_go_calls_without_a_local_candidate_remain_visible(tmp_path: Path) -> None:
    source = b"package p\nfunc (s Server) Run() { external() }\n"
    parsed = parse_source(tmp_path / "main.go", "go", source)
    assert [(ref.name, ref.usage_kind, ref.local_target_id) for ref in parsed.references] == [
        ("external", None, None)
    ]


def test_rust_macro_arguments_remain_neutral_across_edits(tmp_path: Path) -> None:
    path = tmp_path / "lib.rs"
    source = "fn sink() {}\nfn run() { let λ = wrap!(crate::nested::sink(1)); }"
    path.write_bytes(source.encode())
    parsed = parse_source(path, "rust", source.encode(), tmp_path)
    (arg,) = [r for r in parsed.references if r.name == "sink"]
    assert arg.usage_kind == "macro-argument" and arg.local_target_id is None
    assert arg.start_byte_col == source.splitlines()[1].encode().index(b"sink") + 1
    index_workspace(tmp_path)
    index = SymbolIndex(db_path(tmp_path))
    ids = {s.name: s.id for s in parsed.symbols}
    request = InspectRequest((ids["run"], ids["sink"]), mode="path")
    assert (
        json.loads(inspect_symbols(index, request, workspace_root=tmp_path))["status"]
        == "not-found"
    )
    path.write_text("fn sink() {}\nfn run() { sink(); }")
    reconcile_workspace(tmp_path)
    assert json.loads(inspect_symbols(index, request, workspace_root=tmp_path))["status"] == "found"
    path.write_text("fn sink() {}\nfn run() { other::wrap!(sink()); }")
    reconcile_workspace(tmp_path)
    with closing(sqlite3.connect(db_path(tmp_path))) as db:
        assert db.execute(
            "SELECT usage_kind, resolution FROM relations WHERE to_name='sink'"
        ).fetchall() == [("macro-argument", "unique-name")]
    assert (
        json.loads(inspect_symbols(index, request, workspace_root=tmp_path))["status"]
        == "not-found"
    )


@pytest.mark.parametrize(
    "expression",
    [
        "wrap!(x.sink())",
        "wrap!(x + sink())",
        "wrap!(fn sink() {})",
        "wrap!(sink!())",
        "wrap!(first(), sink())",
        "wrap! { sink() }",
        "cfg!(sink(a))",
        "std::stringify!(sink())",
    ],
)
def test_rust_macro_tokens_without_path_argument(tmp_path: Path, expression: str) -> None:
    data = f"fn run() {{ {expression}; }}".encode()
    refs = parse_source(tmp_path / "lib.rs", "rust", data).references
    assert all(r.usage_kind != "macro-argument" for r in refs)


def test_rust_field_is_not_a_name_hint_for_method_or_path_syntax(tmp_path: Path) -> None:
    caller = tmp_path / "lib.rs"
    caller.write_text(
        "fn run(x: X) {\n"
        "    (x.act)(); let f = x.act;\n"
        "    x.act(); other::act(); act!(); act();\n"
        "    wrap!(act());\n"
        "}\n"
    )
    target = tmp_path / "other.rs"
    field = "pub struct X { pub act: fn() }"
    target.write_text(field)

    def sites() -> list[tuple[int, str, str | None, str | None]]:
        with closing(sqlite3.connect(db_path(tmp_path))) as db:
            return db.execute(
                """SELECT r.start_line, r.resolution, r.usage_kind, s.kind
                   FROM relations r LEFT JOIN symbols s ON s.id=r.to_symbol_id
                   WHERE r.to_name='act' AND r.kind='references'
                   ORDER BY r.start_line, r.start_byte_col"""
            ).fetchall()

    index_workspace(tmp_path)
    original = sites()
    assert original == [(3, "unresolved", None, None)] * 4 + [
        (4, "unique-name", "macro-argument", "field")
    ]
    target.write_text("pub fn act() {}")
    reconcile_workspace(tmp_path)
    assert sites() == [(3, "unique-name", None, "function")] * 4 + [
        (4, "unique-name", "macro-argument", "function")
    ]
    target.write_text(field)
    reconcile_workspace(tmp_path)
    assert sites() == original
