from pathlib import Path

import pytest

from research.navigation.compilers.rust_calls import audit
from synapse.core.indexing import index_workspace


def test_hir_join_checks_both_owners_and_byte_columns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    root = tmp_path / "probe"
    root.mkdir()
    source = root / "lib.rs"
    caller = "fn start() { /* λ */ sink(); sink(); }"
    source.write_text(f"/// Docs\n#[inline]\nfn sink() {{}}\n{caller}\n")
    index_workspace(root, force=True)
    file = "/probe/src/lib.rs"
    signatures = "".join(
        f"DefId(0:{owner} ~ example) => OwnerNodes {{\n"
        f"lifetime_elision_allowed: false,\n}},\nspan: {file}:{line}:1: {line}:10 (#0),\n"
        for owner, line in ((1, 3), (2, 4))
    )
    paths = "".join(
        "kind: Call(\nExpr {\nhir_id: id\nkind: Path(\nResolved(\nNone,\nPath {\n"
        f"span: {file}:4:{col}: 4:{col + 4} (#0),\nres: Def(\nFn,\nDefId(0:{target} ~ example),\n"
        for col, target in ((caller.index("sink") + 1, 1), (caller.rindex("sink") + 1, 2))
    )
    dump = tmp_path / "probe.hir"
    dump.write_text(signatures + paths)
    assert audit(root, dump) == {"match": 1, "wrong_target": 1}
    dump.write_text("")
    with pytest.raises(ValueError, match="No matching"):
        audit(root, dump)
    source.write_text("fn changed() {}")
    with pytest.raises(ValueError, match="Stale index"):
        audit(root, dump)
