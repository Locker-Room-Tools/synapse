"""Structural call evidence for TypeScript module functions."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from synapse.core.indexing import index_workspace
from synapse.core.watch.reconcile import reconcile_workspace
from synapse.core.workspace import db_path


def _trusted(root: Path) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(db_path(root))) as db:
        return db.execute(
            """
            SELECT r.to_name, s.file_path
            FROM relations AS r JOIN symbols AS s ON r.to_symbol_id = s.id
            WHERE r.from_file_path = 'main.ts' AND r.usage_kind = 'invocation'
              AND r.resolution IN ('scoped', 'exact')
            ORDER BY r.start_line, r.start_byte_col
            """
        ).fetchall()


def test_bare_calls_to_local_and_imported_implementations(tmp_path: Path) -> None:
    (tmp_path / "main.ts").write_text(
        "import { run } from './lib.js';\n"
        "export function go(){ const π = 1; local(); run(π); obj.run(); }\n"
        "function local(){}\n"
    )
    (tmp_path / "lib.ts").write_text(
        "export function run(x: number): void;\nexport function run(x: any){}"
    )
    (tmp_path / "other.ts").write_text("function local(){} function run(){}")
    index_workspace(tmp_path)
    assert _trusted(tmp_path) == [("local", "main.ts"), ("run", "lib.ts")]


@pytest.mark.parametrize("writer", ["index", "watch"])
def test_export_and_competitor_updates(tmp_path: Path, writer: str) -> None:
    (tmp_path / "main.ts").write_text("import {run} from './lib.js'; function go(){run()}")
    target = tmp_path / "lib.ts"
    exported = "export function run(){}"
    target.write_text(exported)
    index_workspace(tmp_path)

    def verify(expected: bool) -> None:
        if writer == "index":
            index_workspace(tmp_path)
        else:
            reconcile_workspace(tmp_path)
        assert _trusted(tmp_path) == ([("run", "lib.ts")] if expected else [])

    verify(True)
    for changed in ("function run(){}", exported + "\nif (flag) run = other"):
        target.write_text(changed)
        verify(False)
        target.write_text(exported)
        verify(True)
    for suffix in (".tsx", ".js", ".d.ts"):
        other = tmp_path / ("lib" + suffix)
        other.write_text("// No declarations")
        verify(False)
        other.unlink()
        verify(True)
    target.unlink()
    verify(False)
    target.write_text(exported)
    verify(True)
