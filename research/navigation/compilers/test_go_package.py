from pathlib import Path

import pytest

from research.navigation.compilers.go_package import audit, candidates
from research.navigation.compilers.rust_calls import Site


def test_method_owner_and_multibyte_columns(tmp_path: Path) -> None:
    source = "package p\ntype T int\nfunc (t T) Call() { π := 1; f(π); t.f(π) }\n".encode()
    target = b"package p\nfunc f(i int) {}\nfunc (t T) f(i int) {}\n"
    (tmp_path / "source.go").write_bytes(source)
    (tmp_path / "target.go").write_bytes(target)
    (tmp_path / "other_test.go").write_text("package p_test\nfunc f() {}\n")
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "other.go").write_text("package p\nfunc f() {}\n")
    site = Site("source.go", 3, source.splitlines()[2].index(b"f(") + 1)
    assert candidates(tmp_path) == {
        site: ("f", source.index(b"func"), "target.go", target.index(b"f("))
    }


@pytest.mark.parametrize(
    "source",
    [
        "func call(f func()) { f() }",
        "func call(g, f func()) { f() }",
        "func call() { f := func() {}; f() }",
        "func call() { f := f(); _ = f }",
        "func call() { var f func(); f() }",
        "func call() { type f int; _ = f(0) }",
        "func call() { for _, f := range fs { f() } }",
        "func call() { select { case f := <-ch: f() } }",
        "func call() { go func() { f() }() }",
        "var value = f()",
        'import . "other"\nfunc call() { f() }',
        'import f "other"\nfunc call() { f() }',
        'import "C"\nfunc call() { f() }',
    ],
)
def test_indirect_and_shadowed_calls(tmp_path: Path, source: str) -> None:
    (tmp_path / "caller.go").write_text(f"package p\n{source}\n")
    (tmp_path / "target.go").write_text("package p\nfunc f() {}\n")
    assert not candidates(tmp_path)


@pytest.mark.parametrize("role", ["caller", "target"])
@pytest.mark.parametrize(
    ("filename", "header"),
    [
        ("other_windows.go", ""),
        ("other_amd64.go", ""),
        ("other_linux_arm64.go", ""),
        ("other_test.go", ""),
        ("_other.go", ""),
        (".other.go", ""),
        ("other.go", "//go:build enabled\n\n"),
        ("other.go", "// +build !disabled\n\n"),
    ],
)
def test_conditional_and_excluded_files(
    tmp_path: Path, role: str, filename: str, header: str
) -> None:
    for side, body in [("caller", "func call() { f() }"), ("target", "func f() {}")]:
        path = tmp_path / (filename if side == role else f"{side}.go")
        path.write_text((header if side == role else "") + f"package p\n{body}\n")
    assert not candidates(tmp_path)


@pytest.mark.parametrize(
    "competitor",
    [
        "package q",
        "package p\nfunc f() {}",
        "//go:build debug\n\npackage p\nfunc f() {}",
        "package p\nvar f func()",
        "package p\nconst a, f = 1, 2",
        "package p\ntype f int",
        "package p\nfunc broken(",
    ],
)
def test_package_change_invalidates_target(tmp_path: Path, competitor: str) -> None:
    (tmp_path / "caller.go").write_text("package p\nfunc call() { f() }\n")
    (tmp_path / "target.go").write_text("package p\nfunc f() {}\n")
    assert len(candidates(tmp_path)) == 1
    (tmp_path / "extra.go").write_text(competitor + "\n")
    assert not candidates(tmp_path)


def test_audit_counts_extra_wrong_and_missing_calls(tmp_path: Path) -> None:
    (tmp_path / "caller.go").write_text("package p\nfunc g(){f();f();f();f()}\n")
    (tmp_path / "target.go").write_text("package p\nfunc f() {}\n")
    dump = tmp_path / "calls.tsv"
    dump.write_text(
        "caller.go\t2\t10\tf\tlocal-function\ttarget.go\t2\t10\t15\n"
        "caller.go\t2\t14\tf\tlocal-function\ttarget.go\t2\t11\t15\n"
        "caller.go\t2\t18\tf\tlocal-function\ttarget.go\t2\t10\t16\n"
        "caller.go\t2\t22\tf\tcall\t.\t0\t10\t0\n"
        "missing.go\t2\t1\tf\tlocal-function\ttarget.go\t2\t-1\t15\n"
    )
    assert audit(tmp_path, dump) == {
        "expected": 4,
        "predicted": 4,
        "matched": 1,
        "no_named_caller": 1,
        "other_bare": 1,
    }


def test_audit_accepts_negative_controls_but_rejects_empty_dump(tmp_path: Path) -> None:
    dump = tmp_path / "calls.tsv"
    dump.write_text("caller.go\t2\t10\tlen\tbuiltin\t.\t0\t10\t0\n")
    assert audit(tmp_path, dump) == {"expected": 0, "predicted": 0, "matched": 0, "other_bare": 1}
    dump.write_text("")
    with pytest.raises(ValueError, match="No compiler sites"):
        audit(tmp_path, dump)


def test_index_probe_rejects_an_empty_package(tmp_path: Path) -> None:
    from research.navigation.compilers.go_index import indexed

    with pytest.raises(ValueError, match="No Go source files"):
        indexed(tmp_path)
