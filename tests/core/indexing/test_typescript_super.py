"""Structural call evidence for a direct, same-file TypeScript base method."""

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
            SELECT r.start_line, s.qualified_name, s.start_line
            FROM relations r JOIN symbols s ON s.id=r.to_symbol_id
            WHERE r.from_file_path='main.ts' AND r.usage_kind='invocation'
              AND r.to_name='run' AND r.resolution IN ('scoped','exact')
            ORDER BY r.start_line, r.start_byte_col
            """
        ).fetchall()


def test_explicit_super_uses_the_direct_implementation(tmp_path: Path) -> None:
    (tmp_path / "main.ts").write_text(
        """export abstract class Base<T> {
    protected run(value: T): void;
    protected run(value: T) {}
    static run() {}
}
export class Child extends Base<string> implements Worker {
    override run(value: string) { const go = () => super.run(value); }
    static override run() { super.run() }
}
class Grandchild extends Child {
    run() { super.run("ok") }
}"""
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [(7, "Base.run", 3), (8, "Base.run", 4), (11, "Child.run", 7)]


def test_only_super_uses_the_base_method_at_the_same_line(tmp_path: Path) -> None:
    (tmp_path / "main.ts").write_text(
        """class Base { run() {} }
class Child extends Base {
    run() {}
    start(other: Child) { super.run(); this.run(); other.run(); super.run() }
}"""
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [(4, "Base.run", 1), (4, "Child.run", 3), (4, "Base.run", 1)]


@pytest.mark.parametrize(
    "member",
    [
        "static run() {}",
        "get run() { return () => {} }",
        "set run(f: Worker) {}",
        "run = () => {}",
        "private run() {}",
        "abstract run(): void;",
        "run(): void;",
        "run() {} run() {}",
        "run() {} [key]() {}",
        "run() {} 'run'() {}",
        r"run() {} r\u0075n() {}",
        "run() {} get run() { return fn }",
        "run() {} run = fn",
        "@replace run() {}",
        "run() {} static { this.prototype.run = fn }",
    ],
)
def test_unsupported_or_ambiguous_member(tmp_path: Path, member: str) -> None:
    (tmp_path / "main.ts").write_text(
        f"abstract class Base {{ {member} }} class Child extends Base {{ run() {{ super.run() }} }}"
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


@pytest.mark.parametrize(
    "source",
    [
        "class Base { run() {} } class Base {}",
        "class Base { run() {} } const Base = other",
        "class Base { run() {} } Base = other",
        "class Base { run() {} } Base.prototype.run = other",
        "class Base { run() {} } delete Base.prototype.run",
        "class Base { run() {} } eval(code)",
        "class Base { run() {} } import { Base } from './lib.js'",
        "import type { Base } from './lib.js'",
        "import { Base } from './lib.js'",
        "interface Base { run(): void }",
        "declare class Base { run(): void }",
        "class Parent { run() {} } class Base extends Parent {}",
        "const Base = class { run() {} }",
        "@replace export class Base { run() {} }",
        "class Base { run() {} } function bad(",
    ],
)
def test_no_proven_base(tmp_path: Path, source: str) -> None:
    (tmp_path / "lib.ts").write_text("export class Base { run() {} }")
    (tmp_path / "main.ts").write_text(
        source + "\nclass Child extends Base { run() { super.run() } }"
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


@pytest.mark.parametrize(
    "child",
    [
        "class C extends mixin(Base) { run() { super.run() } }",
        "class C extends lib.Base { run() { super.run() } }",
        "class C extends Base, Other { run() { super.run() } }",
        "class C extends Base { static run() { super.run() } }",
        "function factory(Base: any) { class C extends Base { run() { super.run() } } }",
        "class C extends Base { run() { const obj = { run() { super.run() } } } }",
        "class C extends Base { run() { class D extends Other { field = super.run() } } }",
        "class C extends Base { run() { function inner() { super.run() } } }",
        "class C extends Base { run() { other.run() } }",
        "class C extends Base { run() { super['run']() } }",
    ],
)
def test_no_inferred_dispatch(tmp_path: Path, child: str) -> None:
    (tmp_path / "main.ts").write_text("class Base { run() {} }\n" + child)
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


def test_watch_updates_super_when_only_heritage_or_member_changes(tmp_path: Path) -> None:
    path = tmp_path / "main.ts"
    source = """class A { run() {} }
class B { run() {} }
class Child extends A { run() { super.run() } }"""
    path.write_text(source)
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [(3, "A.run", 1)]
    worker = WatchWorker(tmp_path)
    for code, expected in [
        (source.replace("extends A", "extends B"), [(3, "B.run", 2)]),
        (source.replace("class A {", "class A { static"), []),
        (source.replace("class A {", "class A { [key]() {}"), []),
        (source, [(3, "A.run", 1)]),
    ]:
        path.write_text(code)
        worker.apply_batch(reindex_paths=["main.ts"], remove_paths=[])
        assert _calls(tmp_path) == expected
