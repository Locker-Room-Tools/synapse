from pathlib import Path

import pytest

from research.navigation.compilers.cross_file import audit
from synapse.core.indexing import index_workspace


def test_cross_file_compiler_sites(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    root = tmp_path / "probe"
    root.mkdir()
    (root / "start.go").write_text("package p\nfunc Start() { Sink() }")
    (root / "end.go").write_text("package p\nfunc Sink() {}")
    source = "fn start() { /* λ */ lib::sink(); }"
    (root / "start.rs").write_text(source)
    (root / "lib.rs").write_text("fn sink() {}")
    index_workspace(root, force=True)
    tsv = tmp_path / "sites.tsv"
    tsv.write_text(
        "start.go\t2\t16\tSink\tlocal-function\tend.go\t2\n"
        "start.go\t2\t16\tSink\tlocal-function\tstart.go\t2\n"
    )
    assert audit(root, tsv) == {"scoped_hit_call": 1}

    hir = tmp_path / "sites.hir"
    hir.write_text(
        "DefId(0:1 ~ example) => OwnerNodes {\n"
        "lifetime_elision_allowed: false,\n},\nspan: /probe/src/lib.rs:1:1: 1:10 (#0),\n"
        "kind: Call(\nExpr {\nhir_id: id\nkind: Path(\nResolved(\nNone,\nPath {\n"
        f"span: /probe/src/start.rs:1:{source.index('lib') + 1}: 1:31 (#0),\n"
        "res: Def(\nFn,\nDefId(0:1 ~ example),\n"
    )
    assert audit(root, hir) == {"unique-name_hit": 1}
    hir.write_text(hir.read_text().replace("lib.rs:1:", "lib.rs:2:"))
    assert audit(root, hir) == {"unique-name_miss": 1}


def test_rust_wrapper_names_are_only_possible_competitors(tmp_path: Path) -> None:
    from research.navigation.compilers.rust_wrappers import hidden_names

    path = tmp_path / "lib.rs"
    path.write_text(
        "fn visible() {}\n"
        "gated! { pub fn hidden<T>(x: T) {} fn another() { fn nested() {} } }\n"
        'quote! { "fn ignored()" }\n'
    )
    assert hidden_names([path]) == {"hidden", "another"}
