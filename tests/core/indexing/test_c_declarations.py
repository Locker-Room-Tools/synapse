"""C tag declarations, function declarators and the boundary of call evidence."""

from pathlib import Path

import pytest

from synapse.core.indexing import index_workspace, parse_file, parse_source
from synapse.core.languages import LANGUAGES
from synapse.core.watch.worker import WatchWorker


def test_c_header_keeps_tag_bodies_and_explicit_forwards_only(tmp_path: Path) -> None:
    header = tmp_path / "api.h"
    header.write_text(
        """#ifndef API_H
#define API_H
struct Node /* opaque */;
union Payload;
enum State;
typedef struct Node Node;
typedef union Payload { int number; } Value;
enum State { READY } current;
struct Node { struct Node *next; union Payload data; enum State state; };
struct Node *lookup(enum State state, union Payload *data);
static inline struct Node *as_node(void *p) { return (struct Node *)p; }
#endif
"""
    )
    symbols = parse_file(header, "c", tmp_path)
    assert [
        (s.native_kind, s.name, s.start_line) for s in symbols if s.kind in {"struct", "enum"}
    ] == [
        ("struct_specifier", "Node", 3),
        ("union_specifier", "Payload", 4),
        ("enum_specifier", "State", 5),
        ("union_specifier", "Payload", 7),
        ("enum_specifier", "State", 8),
        ("struct_specifier", "Node", 9),
    ]
    assert [s.name for s in symbols if s.kind == "type"] == ["Node", "Value"]
    assert [s.name for s in symbols if s.kind == "function"] == ["as_node"]


def test_c_only_the_defining_declarator_owns_the_function(tmp_path: Path) -> None:
    parsed = parse_source(
        tmp_path / "api.c",
        "c",
        b"""void (*callback)(int);
int *prototype(void);
char *one(int (*cb)(int)) { cb(0); return 0; }
char **two(void) { return 0; }
char ***three(void) { return 0; }
int (paren)(void) { return 0; }
int (*factory(void))(int) { return 0; }
int (**slot(void))(int) { return 0; }
int *(*allocator(void))(int) { return 0; }
int (*row(void))[2] { return 0; }
""",
        tmp_path,
    )
    functions = [s for s in parsed.symbols if s.kind == "function"]
    assert [s.name for s in functions] == [
        "one",
        "two",
        "three",
        "paren",
        "factory",
        "slot",
        "allocator",
        "row",
    ]
    (ref,) = parsed.references
    assert ref.name == "cb" and ref.from_symbol == functions[0]


@pytest.mark.parametrize(
    "source",
    [
        b"struct Incomplete",
        b"struct Bad *;",
        b"union Truncated { int n;",
        b"int *incomplete(void) {",
        b"int (*variable)(int) {}",
        b"#define DECLARE(name) int *name(void) { return 0; }\nDECLARE(hidden)\n",
        b"#if EXTRA\nint *if(int x) { return 0; }\n#endif\n",
    ],
)
def test_c_recovery_does_not_invent_declarations(tmp_path: Path, source: bytes) -> None:
    parsed = parse_source(tmp_path / "broken.c", "c", source, tmp_path)
    assert not [s for s in parsed.symbols if s.kind in {"struct", "enum", "function"}]


def test_c_macros_and_callbacks_can_shadow_same_named_functions(tmp_path: Path) -> None:
    parsed = parse_source(
        tmp_path / "indirect.c",
        "c",
        b"""int apply(int x) { return x; }
int cb(int x) { return x; }
#define apply(x) (x)
void dispatch(int (*cb)(int), struct Hooks *hooks) {
    apply(1); cb(1); hooks->cb(1); (*cb)(1);
}
""",
        tmp_path,
    )
    assert [(r.name, r.usage_kind) for r in parsed.references] == [
        ("apply", None),
        ("cb", None),
        ("cb", None),
    ]
    assert LANGUAGES["c"].call_usage_kinds == ("invocation",)


def test_c_watch_reconciles_pointer_definition_in_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SYNAPSE_DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "workspace"
    root.mkdir()
    header = root / "api.h"
    header.write_text("struct Item;\nstruct Item *make(void);\n")
    (root / "main.c").write_text('#include "api.h"\nstruct Item *run(void) { return make(); }\n')
    worker = WatchWorker(root)
    worker.apply_batch(reindex_paths=["api.h", "main.c"], remove_paths=[])
    with worker.index.read_session() as reads:
        symbols, relations = reads.file_graph("main.c")
        assert [s["name"] for s in symbols if s["kind"] == "struct"] == []
        assert [r["resolution"] for r in relations if r["to_name"] == "make"] == ["unresolved"]

    header.write_text(
        "struct Item { int count; };\nstatic inline struct Item *make(void) { return 0; }\n"
    )
    worker.apply_batch(reindex_paths=["api.h"], remove_paths=[])
    with worker.index.read_session() as reads:
        snapshot = [reads.file_graph(path) for path in ("api.h", "main.c")]
        (make,) = [s for s in snapshot[0][0] if s["kind"] == "function"]
        (ref,) = [r for r in snapshot[1][1] if r["to_name"] == "make"]
        assert ref["to_symbol_id"] == make["id"]
        assert ref["resolution"] == "unique-name" and ref["usage_kind"] is None
    assert not index_workspace(root, force=True).failed_files
    with worker.index.read_session() as reads:
        assert snapshot == [reads.file_graph(path) for path in ("api.h", "main.c")]
