"""Live go/types controls for the offline site join."""

import shutil
from pathlib import Path

import pytest

from research.engine.graph48 import check, compare, predictions

pytestmark = pytest.mark.skipif(shutil.which("go") is None, reason="offline Go checker required")


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "go.mod").write_text("module example.org/audit\n\ngo 1.24\n")
    return workspace


def test_exact_site_join_and_reverse_check(root: Path) -> None:
    source = """package p
//line fake.go:777
func run() { _ = "é"; helper(); helper() }
"""
    (root / "run.go").write_text(source)
    target = b"package p\nfunc helper() {}\n"
    (root / "help.go").write_bytes(target)
    files, unkeyed = check(root, ["."])
    assert unkeyed == 0
    rows = predictions(root, files)
    first, second = compare(files, rows)
    assert first["site"] == ("run.go", 3, source.splitlines()[2].encode().index(b"helper") + 1)
    assert first["status"] == second["status"] == "call-hit"
    assert first["site"] != second["site"]
    assert first["scope"] == second["scope"] == "cross"
    assert first["compiler"]["Target"] == {"File": "help.go", "Offset": target.index(b"func")}
    a, b = files["run.go"]
    a["Caller"] += 1
    b["Target"]["Offset"] += 1
    assert [r["status"] for r in compare(files, rows)] == ["call-miss", "call-miss"]
    a["Column"] += 1
    assert [r["status"] for r in compare(files, rows)] == ["missing", "call-miss", "call-extra"]
    files["run.go"].append(a)
    with pytest.raises(ValueError, match="Duplicate compiler site"):
        list(compare(files, rows))


def test_selectors_shadowing_and_controls(root: Path) -> None:
    (root / "lib").mkdir()
    (root / "lib/target.go").write_text("package lib\nfunc Imported[T any](x T) {}\n")
    source = b"""package p
import alias "example.org/audit/lib"
type A struct{}
type B struct{}
type C struct{ A }
type Runner interface{ Run() }
func (A) Run() {}
func (B) Run() {}
func (a *A) call() {
    a.Run()
    { a := B{}; a.Run() }
}
func (c C) promoted() { c.Run() }
func caller(r Runner, f func()) {
    alias.Imported[int](1)
    r.Run()
    f()
    _ = len("abc")
    _ = int(1)
    go func(){ alias.Imported(1) }()
}
"""
    (root / "run.go").write_bytes(source)
    files, unkeyed = check(root, ["./..."])
    assert unkeyed == 1
    rows = list(compare(files, predictions(root, files)))
    assert [r["compiler"]["Kind"] for r in rows] == [
        "method",
        "method",
        "method",
        "import",
        "interface",
        "indirect",
        "builtin",
        "conversion",
        "import",
    ]
    ordinary, shadow, promoted, imported = rows[:4]
    assert [r["candidate"] for r in rows[:3]] == ["hit", "miss", None]
    assert ordinary["status"] == "call-hit"
    assert shadow["status"] == promoted["status"] == "ambiguous"
    assert ordinary["compiler"]["Target"] == promoted["compiler"]["Target"]
    assert shadow["compiler"]["Target"]["Offset"] == source.index(b"func (B)")
    assert shadow["compiler"]["Candidate"]["Offset"] == source.index(b"func (A)")
    assert imported["scope"] == "cross"
    assert imported["compiler"]["Target"]["File"] == "lib/target.go"
    assert [r["scope"] for r in rows[4:]] == ["control"] * 4 + ["no-owner"]
    assert all(not r["status"].startswith("call-") for r in rows[4:])


def test_receiver_scope_and_inactive_build_variants(root: Path) -> None:
    (root / "go.go").write_text("""package p
import "unsafe"
type A int
type B int
var a B
func (B) Run() int { return 1 }
func (a *A) call(_ [unsafe.Sizeof(a.Run())]byte, ch chan B, x any) {
    a.Run()
    { const _, a B = 0, 1; a.Run() }
    { type a = B; a.Run(0) }
    switch a := x.(type) { case B: a.Run() }
    select { case a := <-ch: a.Run() }
    a.Run()
}
""")
    (root / "target.go").write_text("package p\nfunc (*A) Run() int { return 2 }\n")
    files, _ = check(root, ["."])
    rows = [r for r in compare(files, predictions(root, files)) if r["compiler"]["Name"] == "Run"]
    assert [r["compiler"]["Target"]["File"] for r in rows] == [
        "go.go",
        "target.go",
        "go.go",
        "go.go",
        "go.go",
        "go.go",
        "target.go",
    ]
    assert [r["site"][1] for r in rows if r["status"].startswith("call-")] == [8, 13]
    assert all(r["status"] != "call-miss" for r in rows)
    (root / "variant.go").write_text(
        "//go:build alternative\n\npackage p\nfunc (A) Run() int { return 3 }\n"
    )
    unchanged, _ = check(root, ["."])
    assert files == unchanged
    assert all(
        not r["status"].startswith("call-") for r in compare(files, predictions(root, files))
    )


def test_typed_selectors_against_compiler(root: Path) -> None:
    (root / "a.go").write_text("package p\ntype A struct{}\nfunc (*A) Run() {}\n")
    (root / "b.go").write_text("package p\ntype B struct{}\nfunc (B) Run() {}\n")
    (root / "caller.go").write_text("""package p
type Runner interface { Run() }
var g B
func call(x, y *A, z B, r Runner) {
    x.Run()
    defer y.Run()
    z.Run()
    r.Run()
    var v, w A
    v.Run()
    w.Run()
    var p *A
    p.Run()
    q := &B{}
    q.Run()
    var j = A{}
    j.Run()
    { x := B{}; x.Run() }
    { type A = B; var t A; t.Run() }
    { type A = B; s := A{}; s.Run() }
    var f func(g A)
    _ = f
    g.Run()
    { g.Run(); g := A{}; g.Run() }
}
func generic[A Runner](x A) { x.Run() }
""")
    files, _ = check(root, ["."])
    rows = list(compare(files, predictions(root, files)))
    assert [r["compiler"]["Kind"] for r in rows] == (
        ["method"] * 3 + ["interface"] + ["method"] * 11 + ["interface"]
    )
    assert [r["site"][1] for r in rows if r["status"] == "call-hit"] == [
        5,
        6,
        7,
        10,
        11,
        13,
        15,
        17,
        24,
    ]
    assert [r["compiler"]["Target"]["File"] for r in rows[11:15]] == [
        "b.go",
        "b.go",
        "b.go",
        "a.go",
    ]
    assert not any(r["status"] in ("call-miss", "call-extra") for r in rows)

    (root / "variant.go").write_text("//go:build alt\n\npackage p\ntype A struct{}\n")
    assert check(root, ["."])[0] == files
    variant = list(compare(files, predictions(root, files)))
    assert [r["site"][1] for r in variant if r["status"].startswith("call-")] == [7, 15]


def test_package_factory_selectors_against_compiler(root: Path) -> None:
    (root / "a.go").write_text("package p\ntype A struct{}\nfunc (*A) Run() {}\n")
    (root / "b.go").write_text("package p\ntype B struct{}\nfunc (B) Run() {}\n")
    factory = "package p\nfunc New() *A { return nil }\n"
    variable = "package p\nvar Current = New()\n"
    (root / "factory.go").write_text(factory)
    (root / "var.go").write_text(variable)
    (root / "caller.go").write_text("""package p
type Runner interface { Run() }
func run(r Runner) {
    Current.Run()
    { Current := B{}; Current.Run() }
    { Current := r; Current.Run() }
    if Current := (B{}); true { Current.Run() }
    go func() { Current.Run() }()
    defer Current.Run()
}
func shadow(Current B) { Current.Run() }
""")
    files, _ = check(root, ["."])

    def hits() -> list[int]:
        rows = list(compare(files, predictions(root, files)))
        assert all(r["status"] not in ("call-miss", "call-extra") for r in rows)
        return [r["site"][1] for r in rows if r["status"] == "call-hit"]

    assert hits() == [4, 5, 9, 11]
    for variant in (factory, variable):
        (root / "variant.go").write_text("//go:build alt\n\n" + variant)
        assert check(root, ["."])[0] == files
        assert hits() == [5, 11]


def test_one_step_method_chains_against_compiler(root: Path) -> None:
    (root / "a.go").write_text("package p\ntype A struct{}\nfunc (*A) Run() {}\n")
    (root / "b.go").write_text("package p\ntype B struct{}\nfunc (B) Run() {}\n")
    first = "package p\nfunc (*C) Root() *A { return nil }\n"
    (root / "root.go").write_text(first)
    (root / "types.go").write_text("""package p
type C struct{}
type Runner interface { Run() }
type Promoted struct{ *A }
type Field struct{ Root func() B }
type Alias = *A
func (*C) Parent() B { return B{} }
func (*C) Dynamic() Runner { return B{} }
func (*C) Embedded() Promoted { return Promoted{} }
func (*C) ViaAlias() Alias { return nil }
func (*C) Again() *C { return nil }
func (B) Root() B { return B{} }
func New() *C { return nil }
var Current = New()
""")
    (root / "caller.go").write_text("""package p
func (c *C) call(f Field) {
    c.Root().Run()
    defer c.Parent().Run()
    c.Dynamic().Run()
    c.Embedded().Run()
    c.ViaAlias().Run()
    f.Root().Run()
    { c := B{}; c.Root().Run() }
    go func() { c.Root().Run() }()
    c.Again().Root().Run()
    Current.Root().Run()
    { Current := B{}; Current.Root().Run() }
}
""")
    files, _ = check(root, ["."])

    def hits() -> list[int]:
        rows = list(compare(files, predictions(root, files)))
        assert all(r["status"] not in ("call-miss", "call-extra") for r in rows)
        return [
            r["site"][1]
            for r in rows
            if r["compiler"]["Name"] == "Run" and r["status"] == "call-hit"
        ]

    assert hits() == [3, 4, 12, 13]
    for variant, expected in [
        (first, [4, 13]),
        ("package p\nfunc (*A) Run() {}\n", [4, 13]),
        ("package p\ntype B struct{}\n", [3, 12]),
    ]:
        (root / "variant.go").write_text("//go:build alt\n\n" + variant)
        assert check(root, ["."])[0] == files
        assert hits() == expected


def test_direct_struct_field_against_compiler(root: Path) -> None:
    (root / "a.go").write_text("package p\ntype A struct{}\nfunc (*A) Run() {}\n")
    (root / "b.go").write_text("package p\ntype B struct{}\nfunc (B) Run() {}\n")
    (root / "types.go").write_text("""package p
type Runner interface { Run() }
type Alias = *A
type Embedded struct{ *A }
type Other struct{ item B }
type Promoted struct{ Other }
type Callback struct{ Run func() }
type C struct{
    item *A
    left, right B
    value A
    viaAlias Alias
    dynamic Runner
    embed Embedded
    callback Callback
    other Other
}
""")
    (root / "caller.go").write_text("""package p
func (c *C) call(p Promoted, e Embedded) {
    c.item.Run()
    defer c.right.Run()
    c.value.Run()
    c.viaAlias.Run()
    c.dynamic.Run()
    c.embed.Run()
    c.callback.Run()
    c.other.item.Run()
    p.item.Run()
    e.A.Run()
    { c := Other{}; c.item.Run() }
    go func() { c.item.Run() }()
}
func local() { x := &Other{}; x.item.Run() }
func parameter(x C) { x.left.Run() }
func shadow() { type C = Other; var x C; x.item.Run() }
func nested(c C) { if c := (Other{}); true { c.item.Run() } }
""")
    files, _ = check(root, ["."])

    def hits() -> list[int]:
        rows = list(compare(files, predictions(root, files)))
        assert all(r["status"] not in ("call-miss", "call-extra") for r in rows)
        return [r["site"][1] for r in rows if r["status"] == "call-hit"]

    assert hits() == [3, 4, 5, 16, 17]
    for variant, expected in [
        ("type C struct{ item B }", [16]),
        ("type A struct{}", [4, 16, 17]),
        ("func (B) Run() {}", [3, 5]),
    ]:
        (root / "variant.go").write_text(f"//go:build alt\n\npackage p\n{variant}\n")
        assert check(root, ["."])[0] == files
        assert hits() == expected


def test_asserted_receivers_against_compiler(root: Path) -> None:
    (root / "types.go").write_text("""package p
type A struct{}
func (*A) Run() {}
type B int
func (B) Run() {}
type Runner interface { Run() }
type Alias = B
type Box[T any] struct{}
func (Box[T]) Run() {}
""")
    (root / "caller.go").write_text("""package p
func call(in any) {
    c := in.(*A)
    defer c.Run()
    var v = in.(B)
    v.Run()
    { c := in.(B); c.Run() }
    go func() { c.Run() }()
    dynamic := in.(Runner); dynamic.Run()
    alias := in.(Alias); alias.Run()
    generic := in.(Box[int]); generic.Run()
    pair, ok := in.(*A); if ok { pair.Run() }
    if x := in.(*A); true { x.Run() }
    in.(*A).Run()
}
func shadow(in any) { type A = B; { c := in.(*A); c.Run() } }
func parameter[A Runner](in any) { c := in.(A); c.Run() }
""")
    files, _ = check(root, ["."])
    rows = list(compare(files, predictions(root, files)))
    assert all(r["status"] not in ("call-miss", "call-extra") for r in rows)
    assert [r["site"][1] for r in rows if r["status"] == "call-hit"] == [4, 6]


def test_range_receivers_against_compiler(root: Path) -> None:
    (root / "types.go").write_text("""package p
type C struct{}
type A struct{}
func (*A) Run() {}
type B int
func (B) Run() {}
type Runner interface { Run() }
type Box[T any] struct{}
func (Box[T]) Run() {}
type Items []*A
func (Items) Run() {}
func (C) Named() Items { return nil }
func (C) List() []*A { return nil }
func (C) Values() []B { return nil }
func (C) Boxes() []Box[int] { return nil }
func (C) Dynamic() []Runner { return nil }
func (C) Table() map[int]*A { return nil }
""")
    (root / "caller.go").write_text("""package p
func call(c C) {
    for i, x := range c.List() {
        if i > 0 { x.Run() }
        { x := B(0); x.Run() }
        go func() { x.Run() }()
    }
    for _, x := range c.Values() { x.Run() }
    for _, x := range c.Boxes() { x.Run() }
    for _, x := range c.Dynamic() { x.Run() }
    for _, x := range c.Table() { x.Run() }
}
func assign(c C, x Runner) {
    for _, x = range c.List() { x.Run() }
    x.Run()
}
func shadow(c C, x B) {
    for _, x := range c.List() { x.Run() }
    x.Run()
}
func generic[T any](c C) { for _, x := range c.List() { x.Run() } }
func named(c C) { for _, x := range c.Named() { x.Run() } }
""")
    files, _ = check(root, ["."])
    rows = list(compare(files, predictions(root, files)))
    assert all(r["status"] not in ("call-miss", "call-extra") for r in rows)
    hits = [r for r in rows if r["status"] == "call-hit"]
    assert [r["site"][1] for r in hits if r["compiler"]["Name"] == "Run"] == [4, 8, 19]
    assert len(hits) == 11
