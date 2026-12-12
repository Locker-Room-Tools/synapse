"""Block-scoped calls must not borrow a class member or an out-of-scope helper."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from synapse.core.indexing import index_workspace
from synapse.core.watch import WatchWorker
from synapse.core.workspace import db_path


def _calls(root: Path) -> list[tuple[int, str, int]]:
    with closing(sqlite3.connect(db_path(root))) as db:
        return db.execute(
            """
            SELECT r.start_line, s.file_path, s.start_line
            FROM relations r JOIN symbols s ON s.id=r.to_symbol_id
            WHERE r.from_file_path='main.ts' AND r.usage_kind='invocation'
              AND r.to_name='run' AND r.resolution IN ('scoped','exact')
            ORDER BY r.start_line, r.start_byte_col
            """
        ).fetchall()


def test_nearest_block_shadows_import_and_method(tmp_path: Path) -> None:
    (tmp_path / "lib.ts").write_text("export function run(){}")
    (tmp_path / "main.ts").write_text(
        """import {run} from './lib.js';
class C {
    run() {}
    start(value = run()) {
        run();
        function run() { return run(); }
        if (value) {
            function run() {}
            const callback = () => run();
        }
        run();
    }
    other() { run(); }
}"""
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [
        (4, "lib.ts", 1),
        (5, "main.ts", 6),
        (6, "main.ts", 6),
        (9, "main.ts", 8),
        (11, "main.ts", 6),
        (13, "lib.ts", 1),
    ]


def test_sibling_functions_and_lexical_shadow_updates(tmp_path: Path) -> None:
    path = tmp_path / "main.ts"
    path.write_text(
        """function outer() {
    function run() {}
    function invoke() { return run() }
    { const run = other; run() }
    { function run() {} run() } { function run() {} run() }
}"""
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [(3, "main.ts", 2), (5, "main.ts", 5), (5, "main.ts", 5)]
    path.write_text(path.read_text().replace("invoke()", "invoke(run: Func)"))
    WatchWorker(tmp_path).apply_batch(reindex_paths=["main.ts"], remove_paths=[])
    assert _calls(tmp_path) == [(5, "main.ts", 5), (5, "main.ts", 5)]


@pytest.mark.parametrize(
    "body",
    [
        "if (flag) { function run() {} } run()",
        "function run() {} function run() {} run()",
        "function run() {} function nested(run: Func){return () => run()}",
        "function run() {} const arrow = run => run()",
        "function run() {} if (flag) { run(); let run = other }",
        "function run() {} { const {run} = obj; run() }",
        "function run() {} try {} catch(run) { run() }",
        "function run() {} for (const run of runners) run()",
        "function run() {} var run = other; run()",
        "function run() {} if (flag) run = other; run()",
        "function run() {} ({run} = other); run()",
        "function run() {} eval('run = other'); run()",
        "function run() {} function nested(){const ru\\u006e = other; run()}",
        "function run() {} obj.run(); other?.run()",
        "function run() {} run(); function bad(",
    ],
)
def test_blocked_helper_cannot_fall_back_to_enclosing_name(tmp_path: Path, body: str) -> None:
    (tmp_path / "main.ts").write_text(f"function outer() {{ {body} }}")
    (tmp_path / "other.ts").write_text("export function run() {}")
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


def test_this_call_cannot_target_a_local_helper(tmp_path: Path) -> None:
    (tmp_path / "main.ts").write_text(
        """class C {
    run() {}
    go() {
        function run() {}
        this.run()
        run()
    }
}"""
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [(6, "main.ts", 4)]


def test_inner_block_helper_shadows_an_outer_parameter_only_in_its_block(tmp_path: Path) -> None:
    (tmp_path / "main.ts").write_text(
        """function outer(run: Func) {
    run();
    {
        function run() {}
        run();
        const invoke = () => run();
        function inner(run: Func) { run(); }
    }
    run();
}
function conflict(run: Func) { function run() {} run(); }
"""
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [(5, "main.ts", 4), (6, "main.ts", 4)]
