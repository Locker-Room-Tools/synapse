"""Go package calls and package-wide invalidation in both writers."""

import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest

from synapse.core.index import ReadProjections, load_repo_map
from synapse.core.indexing import index_workspace, parse_source, references
from synapse.core.watch import WatchWorker
from synapse.core.workspace import db_path


def _graph(root: Path, expected: str | None) -> tuple[object, ...]:
    with closing(sqlite3.connect(db_path(root))) as db:
        calls = db.execute(
            "SELECT s.file_path, r.resolution, r.confidence FROM relations r "
            "LEFT JOIN symbols s ON s.id=r.to_symbol_id WHERE r.usage_kind='invocation'"
        ).fetchall()
        assert calls == ([(expected, "scoped", "medium")] if expected else [])
        db.row_factory = sqlite3.Row
        return (
            db.execute("SELECT * FROM symbols ORDER BY id").fetchall(),
            db.execute("SELECT * FROM relations ORDER BY id").fetchall(),
            db.execute("SELECT * FROM python_import_facts ORDER BY 1, 2, 3").fetchall(),
            load_repo_map(ReadProjections(db)),
        )


_CALLER = "package p\ntype T int\nfunc (t T) call() { sink() }\n"
_TARGET = "// ordinary\n\npackage p\nfunc sink() {}\n"


@pytest.mark.parametrize("watch", [False, True])
def test_package_reconciliation(tmp_path: Path, watch: bool) -> None:
    root = tmp_path / "work"
    clean = tmp_path / "clean"
    for folder in (root, clean):
        (folder / "sub").mkdir(parents=True)
        (folder / "caller.go").write_text(_CALLER)
    index_workspace(root)
    worker = WatchWorker(root)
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
