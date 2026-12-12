"""Cross-check a real compiler binding and a deliberately corrupted target."""

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from research.navigation.compilers.c_calls import audit
from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path


@pytest.mark.skipif(shutil.which("clang") is None, reason="requires Clang")
def test_clang_checks_declaration_offsets_and_target_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SYNAPSE_NO_IGNORE_BOOTSTRAP", "1")
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "types.h").write_text("#define boolean int\n")
    file = root / "main.c"
    file.write_text(
        '#include "types.h"\n'
        "boolean f(void);\n"
        "boolean f(void) { return 1; } int g(void) { return 0; }\n"
        "int run(void) { /* λ */ return f() + g(); }\n"
    )
    index_workspace(root, force=True)
    flags = ["-I", str(tmp_path)]
    assert audit(root, root, flags) == {"match": 2}
    with closing(sqlite3.connect(db_path(root))) as db:
        db.execute(
            "UPDATE relations SET to_symbol_id=(SELECT id FROM symbols WHERE name='g') "
            "WHERE usage_kind='invocation' AND to_name='f'"
        )
        db.commit()
    assert audit(root, root, flags) == {"match": 1, "disagreement": 1}
    file.write_text("int changed;")
    with pytest.raises(ValueError, match="differs from index"):
        audit(root, root, flags)
