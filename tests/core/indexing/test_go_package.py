"""Go package calls and package-wide invalidation in both writers."""

import sqlite3
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.core.index import ReadProjections, load_repo_map
from synapse.core.indexing import index_workspace, parse_source, references
from synapse.core.models import ResolutionMethod
from synapse.core.watch import WatchWorker
from synapse.core.workspace import db_path

type ExpectedCalls = str | tuple[str, ...] | None


@pytest.mark.parametrize(
    ("expr", "name"),
    [
        ("Single[int]()", "Single"),
        ("(Single[int])()", "Single"),
        ("pair.Single[int]()", "Single"),
        ("(pair.Single[int])()", "Single"),
        ("(pair.Make[int, string])()", "Make"),
        ("(Make[int, string])()", "Make"),
        ("Single[int](v)", "Single"),
        ("(Single[int])(v)", "Single"),
        ("pair.Single[int](v)", "Single"),
        ("(pair.Single[int])(v)", "Single"),
        ("Box[int](v)", "Box"),
        ("handlers[i]()", "handlers"),
    ],
)
def test_ambiguous_generic_sites_are_neutral(tmp_path: Path, expr: str, name: str) -> None:
    line = f"func Run() {{ {expr} }}"
    (tmp_path / "main.go").write_text(
        f"package p\nfunc Single[T any]() {{}}\ntype Box[T any] int\n{line}\n"
    )
    assert not index_workspace(tmp_path).failed_files
    with closing(sqlite3.connect(db_path(tmp_path))) as db:
        db.row_factory = sqlite3.Row
        site = ReadProjections(db).reference_at("main.go", 4, line.index(name) + 1)
        assert site is not None
        assert site.usage_kind is None
        assert site.resolution in (ResolutionMethod.UNIQUE_NAME, ResolutionMethod.UNRESOLVED)


def _graph(root: Path, expected: ExpectedCalls) -> tuple[object, ...]:
    with closing(sqlite3.connect(db_path(root))) as db:
        calls = db.execute(
            "SELECT s.file_path, r.resolution, r.confidence FROM relations r "
            "LEFT JOIN symbols s ON s.id=r.to_symbol_id WHERE r.usage_kind='invocation' "
            "ORDER BY r.start_line, r.start_byte_col"
        ).fetchall()
        paths = (expected,) if isinstance(expected, str) else expected or ()
        assert calls == [(path, "scoped", "medium") for path in paths]
        db.row_factory = sqlite3.Row
        return (
            db.execute("SELECT * FROM symbols ORDER BY id").fetchall(),
            db.execute("SELECT * FROM relations ORDER BY id").fetchall(),
            db.execute("SELECT * FROM python_import_facts ORDER BY 1, 2, 3").fetchall(),
            load_repo_map(ReadProjections(db)),
        )


def _check_edits(
    root: Path,
    clean: Path,
    watch: bool,
    changes: Sequence[tuple[dict[str, str | None], ExpectedCalls]],
) -> None:
    index_workspace(root)
    worker = WatchWorker(root)
    for edits, expected in changes:
        for folder in (root, clean):
            for name, body in edits.items():
                if body is None:
                    (folder / name).unlink()
                else:
                    (folder / name).write_text(body)
        if watch:
            worker.apply_batch(
                reindex_paths=[k for k, v in edits.items() if v],
                remove_paths=[k for k, v in edits.items() if v is None],
            )
        else:
            index_workspace(root)
        index_workspace(clean, force=True)
        assert _graph(root, expected) == _graph(clean, expected)


_CALLER = "package p\ntype T int\nfunc (t T) call() { sink() }\n"
_TARGET = "// ordinary\n\npackage p\nfunc sink() {}\n"


@pytest.mark.parametrize("watch", [False, True])
def test_package_reconciliation(tmp_path: Path, watch: bool) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    for folder in (root, clean):
        (folder / "sub").mkdir(parents=True)
        (folder / "caller.go").write_text(_CALLER)
    target = "sink.go"
    changes: list[tuple[dict[str, str | None], str | None]] = [
        ({target: _TARGET}, target),
        ({target: _TARGET.replace("// ordinary", "//go:build debug")}, None),
        ({target: _TARGET}, target),
        ({"third.go": "package q\n"}, None),
        ({"third.go": "package p\nconst a, sink = 1, 2\n"}, None),
        ({"third.go": "package p\nconst a, b = 1, 2\n"}, target),
        ({"third.go": "//go:build debug\n\npackage p\nfunc sink(){}\n"}, None),
        ({"third.go": None}, target),
        ({"caller.go": _CALLER.replace("call()", "call(sink func())")}, None),
        ({"caller.go": _CALLER, "extra_test.go": _TARGET}, target),
        ({"extra_test.go": None, "dup.go": _TARGET}, None),
        ({"dup.go": None, "sub/dup.go": _TARGET}, target),
        ({target: None, "sink_windows.go": _TARGET}, None),
        ({"sink_windows.go": None, "rename.go": _TARGET}, "rename.go"),
        ({"rename.go": None, "sink_test.go": _TARGET}, None),
        ({"sink_test.go": None, target: _TARGET}, target),
        ({target: None}, None),
        ({"sub/dup.go": None, "caller.go": None}, None),
    ]
    _check_edits(root, clean, watch, changes)


@pytest.mark.parametrize(
    ("header", "eligible"),
    [
        ('import . "other"', False),
        ('import sink "other"', False),
        ('import _ "sink"', True),
        ('import renamed "sink"', True),
        ('import "C"', False),
        ('import "other"', True),
        ('import "example.com/sink"', False),
        ("func broken(", False),
    ],
)
def test_package_caller(tmp_path: Path, header: str, eligible: bool) -> None:
    (tmp_path / "caller.go").write_text(_CALLER.replace("type T", header + "\ntype T"))
    (tmp_path / "target.go").write_text(_TARGET)
    index_workspace(tmp_path)
    _graph(tmp_path, "target.go" if eligible else None)


def test_indexed_siblings_only(tmp_path: Path) -> None:
    (tmp_path / ".synapseignore").write_text("ignored.go\n")
    (tmp_path / "target.go").write_text(_TARGET)
    index_workspace(tmp_path)
    (tmp_path / "ignored.go").write_text(_TARGET)
    (tmp_path / "caller.go").write_text(_CALLER)
    worker = WatchWorker(tmp_path)
    worker.apply_batch(reindex_paths=["caller.go"], remove_paths=[])
    _graph(tmp_path, "target.go")
    index_workspace(tmp_path, force=True)
    _graph(tmp_path, "target.go")
    (tmp_path / "ignored.go").unlink()
    index_workspace(tmp_path)
    _graph(tmp_path, "target.go")
    (tmp_path / "target.go").write_text(_TARGET.replace("sink", "other"))
    (tmp_path / "caller.go").write_text(_CALLER + "\n")
    worker.apply_batch(reindex_paths=["caller.go"], remove_paths=[])
    _graph(tmp_path, None)


def test_init_and_blank_identifiers_cannot_be_targets(tmp_path: Path) -> None:
    (tmp_path / "caller.go").write_text("package p\nfunc call() { init(); _() }\n")
    (tmp_path / "other.go").write_text("package p\nfunc init() {}\nfunc _() {}\n")
    index_workspace(tmp_path)
    _graph(tmp_path, None)


def test_symlink_cannot_supply_a_package_target(tmp_path: Path) -> None:
    (tmp_path / "source.txt").write_text(_TARGET)
    try:
        (tmp_path / "target.go").symlink_to(tmp_path / "source.txt")
    except OSError as exc:
        pytest.skip(f"Cannot create symlink: {exc}")
    (tmp_path / "caller.go").write_text(_CALLER)
    index_workspace(tmp_path)
    _graph(tmp_path, None)


@pytest.mark.parametrize("watch", [False, True])
def test_body_edit_reuses_go_package_until_metadata_changes(tmp_path: Path, watch: bool) -> None:
    caller, target = tmp_path / "caller.go", tmp_path / "sink.go"
    caller.write_text(_CALLER)
    target.write_text(_TARGET)
    index_workspace(tmp_path)
    worker = WatchWorker(tmp_path)

    def edit(path: Path, source: str) -> int:
        path.write_text(source)
        with patch.object(references, "parse_source", wraps=parse_source) as parse:
            if watch:
                worker.apply_batch(reindex_paths=[path.name], remove_paths=[])
            else:
                index_workspace(tmp_path)
        return parse.call_count

    assert edit(target, _TARGET.replace("{}", "{ println(1) }")) == 0
    _graph(tmp_path, "sink.go")
    assert edit(caller, _CALLER.replace("call()", "call(sink func())")) == 0
    _graph(tmp_path, None)
    assert edit(caller, _CALLER) == 0
    _graph(tmp_path, "sink.go")
    assert edit(target, _TARGET.replace("// ordinary", "//go:build debug")) == 1
    _graph(tmp_path, None)
    assert edit(target, _TARGET) == 1
    _graph(tmp_path, "sink.go")
    with closing(sqlite3.connect(db_path(tmp_path))) as db:
        db.execute("DELETE FROM python_import_facts WHERE file_id='sink.go' AND kind='go:package'")
        db.commit()
    assert edit(caller, _CALLER + "\n") == 1
    with closing(sqlite3.connect(db_path(tmp_path))) as db:
        db.execute(
            "UPDATE python_import_facts SET value='invalid' WHERE file_id='sink.go' "
            "AND kind='go:package'"
        )
        db.commit()
    assert edit(target, _TARGET + "\n") == 1
    updated = _graph(tmp_path, "sink.go")
    index_workspace(tmp_path, force=True)
    assert _graph(tmp_path, "sink.go") == updated


@pytest.mark.parametrize("watch", [False, True])
def test_changed_go_targets_only_reparse_matching_callers(tmp_path: Path, watch: bool) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    for folder in (root, clean):
        (folder / "other").mkdir(parents=True)
        (folder / "sink.go").write_text(_TARGET)
        (folder / "caller.go").write_text(_CALLER)
        (folder / "idle.go").write_text("package p\nfunc idle() {}\n")
        (folder / "other/caller.go").write_text("package q\nfunc call() { Clash(); idle() }\n")
        (folder / "other/idle.go").write_text("package q\nfunc unused() {}\n")
    index_workspace(root)
    worker = WatchWorker(root)
    for source, expected, reparsed in [
        (_TARGET + "func Fresh() {}\n", "sink.go", []),
        (_TARGET + "func Clash() {}\n", "sink.go", ["other/caller.go"]),
        (_TARGET, "sink.go", ["other/caller.go"]),
        (_TARGET.replace("// ordinary", "//go:build debug"), None, ["caller.go"]),
        (_TARGET, "sink.go", ["caller.go"]),
        (_TARGET.replace("sink", "renamed"), None, ["caller.go"]),
    ]:
        for folder in (root, clean):
            (folder / "sink.go").write_text(source)
        with patch.object(references, "parse_source", wraps=parse_source) as parse:
            if watch:
                worker.apply_batch(reindex_paths=["sink.go"], remove_paths=[])
            else:
                index_workspace(root)
        assert [c.args[0].relative_to(root).as_posix() for c in parse.call_args_list] == reparsed
        index_workspace(clean, force=True)
        assert _graph(root, expected) == _graph(clean, expected)


@pytest.mark.parametrize("collision", [False, True])
def test_pending_sibling_blocks_incremental_target_reuse(tmp_path: Path, collision: bool) -> None:
    target = tmp_path / "sink.go"
    (tmp_path / "q").mkdir()
    other = tmp_path / "q/export.go"
    other.write_text("package q\n")
    pending = tmp_path / "pending.go"
    target.write_text(_TARGET)
    pending.write_text("package p\n")
    (tmp_path / "caller.go").write_text(_CALLER)
    index_workspace(tmp_path)
    worker = WatchWorker(tmp_path)
    pending.write_text("package p\nconst first, sink = 1, 2\n")
    if collision:
        other.write_text("package q\nfunc sink() {}\n")
        worker.apply_batch(reindex_paths=["q/export.go"], remove_paths=[])
    else:
        target.write_text(_TARGET + "func Fresh() {}\n")
        worker.apply_batch(reindex_paths=["sink.go"], remove_paths=[])
    _graph(tmp_path, None)
    worker.apply_batch(reindex_paths=["pending.go"], remove_paths=[])
    updated = _graph(tmp_path, None)
    index_workspace(tmp_path, force=True)
    assert _graph(tmp_path, None) == updated


@pytest.mark.parametrize("watch", [False, True])
@pytest.mark.parametrize(
    ("caller", "expected", "reparsed"),
    [
        (_CALLER, "sink.go", []),
        (_CALLER.replace("sink()", "local()") + "func local() {}\n", "caller.go", []),
        (_CALLER.replace("sink() }", "sink(); x.sink() }"), "sink.go", ["caller.go"]),
        (_CALLER.replace("sink() }", "sink(); other() }"), "sink.go", ["caller.go"]),
    ],
)
def test_go_collision_only_skips_proven_calls(
    tmp_path: Path, watch: bool, caller: str, expected: str, reparsed: list[str]
) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    for folder in (root, clean):
        (folder / "q").mkdir(parents=True)
        (folder / "q/export.go").write_text("package q\n")
        (folder / "caller.go").write_text(caller)
        (folder / "sink.go").write_text(_TARGET)
    index_workspace(root)
    worker = WatchWorker(root)
    for extra in ("func sink() {}\nfunc local() {}\nfunc other() {}\n", ""):
        for folder in (root, clean):
            (folder / "q/export.go").write_text("package q\n" + extra)
        with patch.object(references, "parse_source", wraps=parse_source) as parse:
            if watch:
                worker.apply_batch(reindex_paths=["q/export.go"], remove_paths=[])
            else:
                index_workspace(root)
        assert [c.args[0].relative_to(root).as_posix() for c in parse.call_args_list] == reparsed
        index_workspace(clean, force=True)
        assert _graph(root, expected) == _graph(clean, expected)


def test_receiver_and_parameter_calls_respect_shadowing(tmp_path: Path) -> None:
    source = """package p
type A struct{}
type B int
func (*A) Run() {}
func (B) Run() {}
func (a A) call(other A, values []B, ch chan B, x any) {
    a.Run()
    { a := B(0); a.Run() }
    { var _, a = 0, B(0); a.Run() }
    { const _, a B = 0, 1; a.Run() }
    { type a = B; a.Run(0) }
    if a := B(0); true { a.Run() }
    for a := B(0); false; { a.Run() }
    for _, a := range values { a.Run() }
    switch a := B(0); a { default: a.Run() }
    switch a := x.(type) { case B: a.Run() }
    select { case a := <-ch: a.Run() }
    go func() { a.Run() }()
    func(a B) { a.Run() }(0)
    other.Run()
    defer a.Run()
}
"""
    (tmp_path / "main.go").write_text(source)
    index_workspace(tmp_path)
    with closing(sqlite3.connect(db_path(tmp_path))) as db:
        calls = db.execute(
            "SELECT r.start_line, t.qualified_name, r.resolution, r.confidence FROM relations r "
            "LEFT JOIN symbols t ON t.id=r.to_symbol_id WHERE r.usage_kind='invocation' "
            "ORDER BY r.start_line"
        ).fetchall()
        assert calls == [
            (7, "p.A.Run", "scoped", "medium"),
            (20, "p.A.Run", "scoped", "medium"),
            (21, "p.A.Run", "scoped", "medium"),
        ]


@pytest.mark.parametrize(
    "source",
    [
        "type A = B\ntype B int\nfunc (A) Run() {}\nfunc (a A) call() { a.Run() }",
        "type A[T any] int\nfunc (A[T]) Run() {}\nfunc (a A[T]) call() { a.Run() }",
        "type A struct{ B }\ntype B int\nfunc (B) Run() {}\nfunc (a A) call() { a.Run() }",
        "type A struct{ Run func() }\nfunc (a A) call() { a.Run() }",
        "type A int\nfunc (A) Run() {}\nfunc (a A) call() { (a).Run() }",
        "type A int\nfunc (A) Run() {}\nfunc (a A) call() { a.Run( }",
    ],
)
def test_receiver_abstentions(tmp_path: Path, source: str) -> None:
    (tmp_path / "caller.go").write_text(f"package p\n{source}\n")
    index_workspace(tmp_path)
    _graph(tmp_path, None)


@pytest.mark.parametrize("watch", [False, True])
def test_receiver_package_reconciliation(tmp_path: Path, watch: bool) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    caller = "package p\nfunc (a *A) call() { a.Run() }\n"
    owner = "// ordinary\n\npackage p\ntype A int\n"
    target = "// ordinary\n\npackage p\nfunc (A) Run() {}\n"
    tagged = target.replace("// ordinary", "//go:build debug")
    for folder in (root, clean):
        folder.mkdir()
        (folder / "call.go").write_text(caller)
        (folder / "type.go").write_text(owner)
        (folder / "other.go").write_text("package p\ntype B int\nfunc (B) Run() {}\n")
    changes: list[tuple[dict[str, str | None], str | None]] = [
        ({"run.go": target}, "run.go"),
        ({"run.go": tagged}, None),
        ({"run.go": target}, "run.go"),
        ({"type.go": owner.replace("// ordinary", "// +build alt")}, None),
        ({"type.go": owner}, "run.go"),
        ({"call.go": "//go:build debug\n\n" + caller}, None),
        ({"call.go": caller}, "run.go"),
        ({"run_linux.go": target}, None),
        ({"run_linux.go": None, "dup.go": tagged}, None),
        ({"dup.go": None, "dup_test.go": target}, "run.go"),
        ({"extra.go": owner.replace("// ordinary", "//go:build alt")}, None),
        ({"extra.go": None}, "run.go"),
        ({"run.go": target.replace("(A)", "(B)")}, None),
        ({"run.go": target.replace("(A)", "(*A)")}, "run.go"),
        ({"run.go": None, "run_arm64.go": target}, None),
        ({"run_arm64.go": None, "rename.go": target}, "rename.go"),
        ({"type.go": None}, None),
        ({"type.go": owner}, "rename.go"),
        ({"rename.go": None}, None),
    ]
    _check_edits(root, clean, watch, changes)


@pytest.mark.parametrize("watch", [False, True])
def test_typed_selector_reconciliation(tmp_path: Path, watch: bool) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    a = "package p\ntype A struct{}\nfunc (*A) Run() {}\n"
    b = "package p\ntype B struct{}\nfunc (B) Run() {}\n"
    parameter = "package p\nfunc call(x *A) { x.Run() }\n"
    local = "package p\nfunc call() { var x B; x.Run() }\n"
    for folder in (root, clean):
        folder.mkdir()
        (folder / "call.go").write_text(parameter)
        (folder / "b.go").write_text(b)
    _check_edits(
        root,
        clean,
        watch,
        [
            ({"a.go": a}, "a.go"),
            ({"a.go": "//go:build alt\n\n" + a}, None),
            ({"a.go": a, "call.go": parameter.replace("*A", "*B")}, "b.go"),
            ({"call.go": local}, "b.go"),
            ({"call.go": local.replace("var x B", "type B = A; var x B")}, None),
            ({"call.go": local.replace("var x B", "x := &A{}")}, "a.go"),
            ({"more_windows.go": a}, None),
            ({"more_windows.go": None}, "a.go"),
            ({"a.go": None}, None),
            ({"a.go": a}, "a.go"),
        ],
    )


@pytest.mark.parametrize(
    "caller",
    [
        "func call(a Runner) { a.Run() }",
        "func call[A Runner](a A) { a.Run() }",
        "type H[T Runner] struct{}\nfunc (H[A]) call(a A) { a.Run() }",
        "func call(_ A) { _.Run() }",
        "func call(a ...A) { a.Run() }",
        "func call(a **A) { a.Run() }",
        "func call(a *A) { func() { a.Run() }() }",
        "func call(a *A) { if a := (B{}); true { a.Run() } }",
        "func call(a *A) { { var a B; a.Run() } }",
        "func call() { type A = B; { var a A; a.Run() } }",
        "func call() { type A = B; a := &A{}; a.Run() }",
        "func call() { var f func(a A); _ = f; a.Run() }",
        "func call() { a.Run(); a := A{}; _ = a }",
        "func call() { a, b := A{}, B{}; a.Run(); _ = b }",
        "func call(a *A) { a, b := &A{}, B{}; a.Run(); _ = b }",
        "func call() { var a = someValue; a.Run() }",
        "func call() { a := <-A{}; a.Run() }",
        "func call(in any) { a := in.(Runner); a.Run() }",
        "func call(in any) { a := in.(pkg.A); a.Run() }",
        "func call(in any) { a := in.(**A); a.Run() }",
        "func call(in any) { a, ok := in.(*A); if ok { a.Run() } }",
        "func call[A Runner](in any) { a := in.(A); a.Run() }",
        "func call(in any) { a := in.(A); { a := in.(B); a.Run() }; _ = a }",
    ],
)
def test_unproven_typed_selectors(tmp_path: Path, caller: str) -> None:
    (tmp_path / "main.go").write_text(
        "package p\ntype A struct{}\ntype B struct{}\ntype Runner interface{ Run() }\n"
        "var a B\nfunc (A) Run() {}\nfunc (B) Run() {}\n" + caller + "\n"
    )
    index_workspace(tmp_path)
    _graph(tmp_path, None)


@pytest.mark.parametrize("watch", [False, True])
def test_factory_selector_reconciliation(tmp_path: Path, watch: bool) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    factory = "package p\nfunc New() *A { return nil }\n"
    variable = "package p\nvar (\nCurrent = New()\n)\n"
    caller = "package p\nfunc call() { Current.Run() }\n"
    for folder in (root, clean):
        folder.mkdir()
        (folder / "call.go").write_text(caller)
        (folder / "a.go").write_text("package p\ntype A struct{}\nfunc (*A) Run() {}\n")
        (folder / "b.go").write_text("package p\ntype B struct{}\nfunc (B) Run() {}\n")
        (folder / "factory.go").write_text(factory)
        (folder / "other.go").write_text("package p\nfunc Other() *B { return nil }\n")
    tagged = "//go:build alt\n\n"
    _check_edits(
        root,
        clean,
        watch,
        [
            ({"var.go": variable}, "a.go"),
            ({"var.go": variable.replace("New()", "Other()")}, "b.go"),
            ({"var.go": variable}, "a.go"),
            ({"factory.go": factory.replace("*A", "*B")}, "b.go"),
            ({"factory.go": factory.replace("*A { return nil", "B { return B{}")}, "b.go"),
            ({"factory.go": tagged + factory}, None),
            ({"factory.go": factory}, "a.go"),
            ({"alt.go": tagged + factory}, None),
            ({"alt.go": None}, "a.go"),
            ({"alt_windows.go": variable}, None),
            ({"alt_windows.go": None}, "a.go"),
            ({"var.go": tagged + variable}, None),
            ({"var.go": variable}, "a.go"),
            ({"var.go": variable.replace("var (", 'import . "other"\nvar (')}, None),
            ({"var.go": variable}, "a.go"),
            ({"call.go": caller.replace("call()", "call(Current B)")}, "b.go"),
            ({"call.go": caller}, "a.go"),
            ({"factory.go": None}, None),
            ({"factory.go": factory}, "a.go"),
            ({"var.go": None}, None),
        ],
    )


@pytest.mark.parametrize(
    ("factory", "variable"),
    [
        ("func New() *A { return nil }", "var Current Runner = New()"),
        ("func New() (*A, error) { return nil, nil }", "var Current, _ = New()"),
        ("func New() *A { return nil }", "var Current, other = New(), New()"),
        ("func New() Runner { return nil }", "var Current = New()"),
        ("func New() Alias { return nil }", "var Current = New()"),
        ("func New() **A { return nil }", "var Current = New()"),
        ("func New[T any](x T) *A { return nil }", "var Current = New(1)"),
        ("var New func() *A", "var Current = New()"),
        ("func New() *A { return nil }", "var Current = pkg.New()"),
        ("func New() *A { return nil }", "var Current = New()\nvar Current B"),
        ("func New() *A { return nil }\nfunc New() B { return B{} }", "var Current = New()"),
    ],
)
def test_unproven_package_factories(tmp_path: Path, factory: str, variable: str) -> None:
    (tmp_path / "main.go").write_text(
        "package p\ntype A struct{}\ntype B struct{}\ntype Alias = *A\n"
        "type Runner interface { Run() }\nfunc (*A) Run() {}\n"
        f"{factory}\n{variable}\nfunc call() {{ Current.Run() }}\n"
    )
    index_workspace(tmp_path)
    _graph(tmp_path, None)


@pytest.mark.parametrize(
    "caller",
    [
        'import . "other"\nfunc call() { Current.Run() }',
        'import Current "other"\nfunc call() { Current.Run() }',
        'import "example.org/Current"\nfunc call() { Current.Run() }',
        "func call() (Current B) { Current.Run(); return }",
        "func call() { Current := unknown(); Current.Run() }",
        "func call() { go func() { Current.Run() }() }",
        "func call() { if Current := (B{}); true { Current.Run() } }",
        "func call() { for _, Current := range values { Current.Run() } }",
        "func call() { var Current Runner; Current.Run() }",
    ],
)
def test_package_selector_shadowing(tmp_path: Path, caller: str) -> None:
    (tmp_path / "caller.go").write_text(f"package p\n{caller}\n")
    (tmp_path / "target.go").write_text(
        "package p\ntype A struct{}\nfunc (*A) Run() {}\n"
        "func New() *A { return nil }\nvar Current = New()\n"
    )
    index_workspace(tmp_path)
    _graph(tmp_path, None)


@pytest.mark.parametrize("watch", [False, True])
def test_method_chain_reconciliation(tmp_path: Path, watch: bool) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    caller = "package p\nfunc call(c C) { c.Root().Run() }\n"
    method = "package p\nfunc (C) Root() *A { return nil }\n"
    target = "package p\nfunc (*A) Run() {}\n"
    for folder in (root, clean):
        folder.mkdir()
        (folder / "call.go").write_text(caller)
        (folder / "types.go").write_text(
            "package p\ntype C struct{}\ntype A struct{}\ntype Runner interface { Run() }\n"
        )
        (folder / "a.go").write_text(target)
        (folder / "b.go").write_text("package p\ntype B struct{}\nfunc (B) Run() {}\n")
        (folder / "other.go").write_text("package p\nfunc (B) Root() B { return B{} }\n")
    tagged = "//go:build alt\n\n"
    both = ("root.go", "a.go")
    factory = "package p\nfunc New() *C { return nil }\nvar c = New()\n"
    _check_edits(
        root,
        clean,
        watch,
        [
            ({"root.go": method}, both),
            ({"root.go": method.replace("*A", "*B")}, ("root.go", "b.go")),
            ({"root.go": method.replace("*A", "Runner")}, "root.go"),
            ({"root.go": method}, both),
            ({"alt.go": tagged + method.replace("*A", "*B")}, None),
            ({"alt.go": tagged + target}, "root.go"),
            ({"alt.go": tagged + "package p\ntype A int\n"}, "root.go"),
            ({"alt.go": None}, both),
            ({"root_linux.go": method}, None),
            ({"root_linux.go": None}, both),
            ({"call.go": caller.replace("c C", "c B")}, ("other.go", "b.go")),
            ({"call.go": caller.replace("c.Root().Run()", "{ c := B{}; c.Root().Run() }")}, None),
            ({"call.go": caller}, both),
            ({"a.go": None}, "root.go"),
            ({"a.go": target}, both),
            ({"call.go": caller.replace("c C", ""), "var.go": factory}, both),
            ({"var.go": factory.replace("*C", "*B")}, ("other.go", "b.go")),
            ({"var.go": factory}, both),
            ({"root.go": None}, None),
        ],
    )


@pytest.mark.parametrize(
    "signature",
    [
        "Alias",
        "Runner",
        "**A",
        "(a *A)",
        "(*A, error)",
        "pkg.A",
        "struct{ *A }",
    ],
)
def test_method_chain_requires_direct_result(tmp_path: Path, signature: str) -> None:
    (tmp_path / "caller.go").write_text(
        "package p\ntype C struct{}\ntype A struct{}\ntype Alias = *A\n"
        "type Runner interface { Run() }\nfunc (*A) Run() {}\n"
        f"func (C) Root() {signature}\nfunc call(c C) {{ c.Root().Run() }}\n"
    )
    index_workspace(tmp_path)
    _graph(tmp_path, "caller.go")


@pytest.mark.parametrize("watch", [False, True])
def test_struct_field_reconciliation(tmp_path: Path, watch: bool) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    caller = "package p\nfunc (c *C) call() { c.item.Run() }\n"
    owner = "package p\ntype C struct{ item *A }\n"
    target = "package p\nfunc (*A) Run() {}\n"
    for folder in (root, clean):
        folder.mkdir()
        (folder / "call.go").write_text(caller)
        (folder / "a.go").write_text(target)
        (folder / "types.go").write_text(
            "package p\ntype A struct{}\ntype B struct{}\ntype Other struct{ item B }\n"
        )
        (folder / "b.go").write_text("package p\nfunc (B) Run() {}\n")
    tagged = "//go:build alt\n\n"
    _check_edits(
        root,
        clean,
        watch,
        [
            ({"owner.go": owner}, "a.go"),
            ({"owner.go": owner.replace("*A", "*B")}, "b.go"),
            ({"owner.go": owner.replace("*A", "A")}, "a.go"),
            ({"owner.go": owner.replace("item *A", "Other")}, None),
            ({"owner.go": owner.replace("item", "other")}, None),
            ({"owner.go": owner}, "a.go"),
            ({"alt.go": tagged + owner.replace("*A", "*B")}, None),
            ({"alt.go": tagged + "package p\ntype A int\n"}, None),
            ({"alt.go": tagged + target}, None),
            ({"alt.go": None}, "a.go"),
            ({"call.go": caller.replace("c.item.Run()", "{ c := Other{}; c.item.Run() }")}, None),
            ({"call.go": caller}, "a.go"),
            ({"a.go": None}, None),
            ({"a.go": target}, "a.go"),
            ({"owner.go": tagged + owner}, None),
            ({"owner.go": owner}, "a.go"),
            ({"owner.go": None}, None),
        ],
    )


@pytest.mark.parametrize(
    "fields",
    [
        "item *A; item B",
        "item []B; item *A",
        "item *A; item func() B",
        "item **A",
        "item pkg.A",
        "item struct{ *A }",
        "item Alias",
        "item Runner",
        "nested struct{ item *A }",
    ],
)
def test_unproven_struct_field(tmp_path: Path, fields: str) -> None:
    (tmp_path / "caller.go").write_text(
        "package p\ntype A struct{}\ntype Alias = A\ntype B struct{}\n"
        "type Runner interface { Run() }\nfunc (*A) Run() {}\nfunc (B) Run() {}\n"
        f"type C struct{{ {fields} }}\nfunc call(c C) {{ c.item.Run() }}\n"
    )
    index_workspace(tmp_path)
    _graph(tmp_path, None)


@pytest.mark.parametrize("watch", [False, True])
def test_asserted_receiver_reconciliation(tmp_path: Path, watch: bool) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    caller = "package p\nfunc call(in any) { c := in.(*A); c.Run() }\n"
    target = "package p\ntype A struct{}\nfunc (*A) Run() {}\n"
    for folder in (root, clean):
        folder.mkdir()
        (folder / "call.go").write_text(caller)
        (folder / "b.go").write_text("package p\ntype B struct{}\nfunc (B) Run() {}\n")
    _check_edits(
        root,
        clean,
        watch,
        [
            ({"a.go": target}, "a.go"),
            ({"call.go": caller.replace("*A", "*B")}, "b.go"),
            ({"call.go": caller.replace("c :=", "var c =").replace("*A", "B")}, "b.go"),
            ({"call.go": caller.replace("c :=", "type A = B; c :=")}, None),
            ({"call.go": caller}, "a.go"),
            ({"other_windows.go": target}, None),
            ({"other_windows.go": None}, "a.go"),
            ({"a.go": "package p\ntype A = B\n"}, None),
            ({"a.go": target}, "a.go"),
            ({"a.go": None}, None),
        ],
    )


@pytest.mark.parametrize("watch", [False, True])
def test_range_receiver_reconciliation(tmp_path: Path, watch: bool) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    caller = "package p\nfunc call(c C) { for _, x := range c.List() { x.Run() } }\n"
    method = "package p\ntype C struct{}\nfunc (C) List() []*A { return nil }\n"
    target = "package p\ntype A struct{}\nfunc (*A) Run() {}\n"
    for folder in (root, clean):
        folder.mkdir()
        (folder / "call.go").write_text(caller)
        (folder / "a.go").write_text(target)
        (folder / "b.go").write_text("package p\ntype B struct{}\nfunc (B) Run() {}\n")
    both = ("list.go", "a.go")
    _check_edits(
        root,
        clean,
        watch,
        [
            ({"list.go": method}, both),
            ({"list.go": method.replace("[]*A", "[]B")}, ("list.go", "b.go")),
            ({"list.go": method.replace("[]*A", "map[int]*A")}, "list.go"),
            ({"list.go": method}, both),
            ({"call.go": caller.replace("for _, x :=", "var x *A; for _, x =")}, "list.go"),
            ({"call.go": caller.replace("x.Run()", "{ x := B{}; x.Run() }")}, "list.go"),
            ({"call.go": caller}, both),
            ({"other_windows.go": target}, "list.go"),
            ({"other_windows.go": None}, both),
            ({"a.go": None}, "list.go"),
            ({"a.go": target}, both),
            ({"list.go": None}, None),
        ],
    )
