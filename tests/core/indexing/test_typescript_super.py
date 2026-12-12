"""Structural call evidence for a direct TypeScript base method."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from synapse.core.index import SymbolIndex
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
        "import { Base } from './lib.js'; import { Base } from './other.js'",
        "import { Base } from './lib.js'; Base.prototype.run = other",
        "import { Base } from './lib.js'; delete Base.prototype.run",
        "import { Base } from './lib.js'; const Base = other",
        "import { type Base } from './lib.js'",
        "import { Original as Base } from './lib.js'",
        "import Base from './lib.js'",
        "import { Base } from 'lib.js'",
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


@pytest.mark.parametrize("placement", ["local", "exporter", "importer"])
@pytest.mark.parametrize(
    ("mutation", "static"),
    [
        ("Object.assign(/* target */ Base.prototype, {run() {}})", ""),
        ("Object.defineProperty(Base.prototype, 'run', {value: other})", ""),
        ("Object.defineProperties(Base, {run: {value: other}})", "static "),
        ("Object.setPrototypeOf(Base.prototype, other)", ""),
        ("Reflect.defineProperty(Base, 'run', {value: other})", "static "),
        ("Reflect.deleteProperty(Base.prototype, 'run')", ""),
        ("Reflect.set(Base, 'run', other)", "static "),
        ("Reflect.setPrototypeOf(Base.prototype, other)", ""),
    ],
)
def test_direct_base_mutations_veto_super(
    tmp_path: Path, placement: str, mutation: str, static: str
) -> None:
    base = f"class Base {{ {static}run() {{}} }};"
    caller = f"class Child extends Base {{ {static}run() {{ super.run() }} }}"
    if placement == "local":
        main = f"{base} {mutation}; {caller}"
    else:
        library = f"export {base}"
        main = "import { Base } from './lib.js';"
        if placement == "exporter":
            library += f" {mutation};"
        else:
            main += f" {mutation};"
        (tmp_path / "lib.ts").write_text(library)
        main += f" {caller}"
    (tmp_path / "main.ts").write_text(main)
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


def test_nontarget_base_references_keep_super_proof(tmp_path: Path) -> None:
    (tmp_path / "main.ts").write_text(
        "class Base { run() {} }\n"
        "Object.assign(other, Base.prototype);\n"
        "Object.getOwnPropertyDescriptor(Base.prototype, 'run');\n"
        "Reflect.get(Base.prototype, 'run');\n"
        "class Child extends Base { run() { super.run() } }"
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [(5, "Base.run", 1)]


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


def test_imported_base_uses_the_named_module_and_matching_method(tmp_path: Path) -> None:
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib/base.ts").write_text(
        """export abstract class Base<T> {
    protected run(value: T): void;
    protected run(value: T) {}
    static run() {}
}
export class Other { run() {} }
export function run() {}"""
    )
    (tmp_path / "other.ts").write_text("export class Base { run() {} }")
    (tmp_path / "main.ts").write_text(
        """import { Base, run } from "./lib/base.js";
class Child extends Base<string> {
    run() { const go = () => super.run("ok"); run(); }
    static run() { super.run() }
}"""
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == [(3, "Base.run", 3), (3, "run", 7), (4, "Base.run", 4)]


@pytest.mark.parametrize(
    "target",
    [
        "class Base { run() {} }",
        "export default class Base { run() {} }",
        "export class Base { private run() {} }",
        "export class Base { private run(): void; run() {} }",
        "export class Base { run() {} run() {} }",
        "export class Base { run() {} } export class Base {}",
        "export class Base { run() {} } export {Other as Base} from './other.js'",
        "export class Base { run() {} } export * as Base from './other.js'",
        "export class Base { run() {} } Base.prototype.run = other",
        "export class Base { run() {} } delete Base.prototype.run",
        "export class Base extends Parent {} class Parent { run() {} }",
        "export class Base { static run() {} }",
        "export class Base { get run() { return fn } }",
        "export class Base { run() {} [key]() {} }",
        "export {Base} from './other.js'",
        "export function run() {}",
    ],
)
def test_imported_base_requires_a_unique_direct_implementation(tmp_path: Path, target: str) -> None:
    (tmp_path / "other.ts").write_text("export class Base { run() {} }")
    (tmp_path / "lib.ts").write_text(target)
    (tmp_path / "main.ts").write_text(
        "import {Base} from './lib.js'; class C extends Base { run() { super.run() } }"
    )
    index_workspace(tmp_path)
    assert _calls(tmp_path) == []


@pytest.mark.parametrize("writer", ["watch", "index"])
def test_imported_super_rechecks_unchanged_ids_and_competing_paths(
    tmp_path: Path, writer: str
) -> None:
    target = tmp_path / "lib.ts"
    exported = "export class Base { run() {} }"
    target.write_text(exported)
    (tmp_path / "main.ts").write_text(
        "import {Base} from './lib.js'; class C extends Base { run() { super.run() } }"
    )
    index_workspace(tmp_path)
    expected = [(1, "Base.run", 1)]
    assert _calls(tmp_path) == expected
    worker = WatchWorker(tmp_path)

    def update(path: Path, source: str | None) -> None:
        if source is None:
            path.unlink()
        else:
            path.write_text(source)
        if writer == "index":
            index_workspace(tmp_path)
        else:
            worker.apply_batch(
                reindex_paths=[path.name] if source else [],
                remove_paths=[] if source else [path.name],
            )

    for edited in (
        exported.removeprefix("export "),
        exported.replace("run", "private run"),
        exported.replace("run", "static run"),
        exported + " Base.prototype.run = replacement",
        exported + " Object.assign(Base.prototype, {run() {}})",
        None,
    ):
        update(target, edited)
        assert _calls(tmp_path) == []
        update(target, exported)
        assert _calls(tmp_path) == expected
    for suffix in (".tsx", ".js", ".d.ts", ".jsx"):
        sibling = target.with_suffix(suffix)
        update(sibling, "// competing path without symbols")
        assert _calls(tmp_path) == []
        update(sibling, None)
        assert _calls(tmp_path) == expected


def test_pending_imported_base_change_cannot_add_proof(tmp_path: Path) -> None:
    target = tmp_path / "lib.ts"
    target.write_text("class Base { run() {} }")
    caller = tmp_path / "main.ts"
    caller.write_text(
        "import {Base} from './lib.js'; class C extends Base { run() { super.run() } }"
    )
    index_workspace(tmp_path)
    worker = WatchWorker(tmp_path)
    target.write_text("export class Base { run() {} }")
    caller.write_text(caller.read_text() + "\n")
    worker.apply_batch(reindex_paths=["main.ts"], remove_paths=[])
    assert _calls(tmp_path) == []
    worker.apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
    assert _calls(tmp_path) == [(1, "Base.run", 1)]


def test_pending_base_sites_are_distinct_from_ordinary_member_calls(tmp_path: Path) -> None:
    base = tmp_path / "lib.ts"
    base.write_text("export class Base { private run() {} }")
    for path, receiver in [("ordinary.ts", "this"), ("main.ts", "super")]:
        (tmp_path / path).write_text(
            "import {Base} from './lib.js'; class C extends Base { "
            f"start() {{ {receiver}.run() }} }}"
        )
    index_workspace(tmp_path)
    with SymbolIndex(db_path(tmp_path)).read_session() as reads:
        assert reads.reference_source_files(["run"], super_only=True) == {"main.ts"}
        assert reads.reference_source_files(["run"]) == {"main.ts", "ordinary.ts"}
    base.write_text("export class Base { run() {} }")
    WatchWorker(tmp_path).apply_batch(reindex_paths=["lib.ts"], remove_paths=[])
    assert _calls(tmp_path) == [(1, "Base.run", 1)]
