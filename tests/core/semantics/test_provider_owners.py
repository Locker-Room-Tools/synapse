"""A named call owner must not be replaceable by a fieldless invocation."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest
from tree_sitter import Parser, Query, QueryCursor

from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.languages import get_installed_language, to_treesitter_name
from synapse.core.semantics import Evidence, Location, Snapshot, bind
from synapse.core.workspace import db_file_path


@pytest.mark.parametrize(
    ("file", "raw"),
    [
        ("app.go", b"package app\nfunc start() { leaf() }\nfunc leaf() {}\nfunc peer() {}\n"),
        ("App.cs", b"class App { void start() { leaf(); } void leaf() {} void peer() {} }"),
        ("app.rs", b"fn start() { leaf(); } fn leaf() {} fn peer() {}"),
        ("app.ts", b"function start() { leaf(); } function leaf() {} function peer() {}"),
        ("app.py", b"def start(): leaf()\ndef leaf(): pass\ndef peer(): pass\n"),
    ],
)
def test_named_owner_and_fieldless_use(tmp_path: Path, file: str, raw: bytes) -> None:
    (tmp_path / file).write_bytes(raw)
    assert not index_workspace(tmp_path).failed_files
    snap = Snapshot.capture(
        tmp_path, {file: raw}, provider="fixture", version="1", build="local", generation="a"
    )

    def token(name: bytes, at: int = 0) -> Location:
        offset = raw.index(name, at)
        return Location(file, offset, offset + len(name), ())

    owner, site = token(b"start"), token(b"leaf")
    target = token(b"leaf", site.end)
    fact = Evidence(snap, site, "call", "leaf", (target,), owner)
    with SymbolIndex(db_file_path(tmp_path), read_only=True).read_session() as reads:
        rows = {s.name: s for s in reads.list_symbols_for_file(file)}
        caller = rows["start"]
        tree = Parser(get_installed_language(to_treesitter_name(caller.language))).parse(raw)
        name = tree.root_node.descendant_for_byte_range(owner.start, owner.end)
        assert name and name.parent and name.parent.child_by_field_name("name") == name
        edge = bind(reads, fact, snap).call_site
        assert edge and (edge.from_symbol_id, edge.to_symbol_id) == (caller.id, rows["leaf"].id)
        peer = token(b"peer")
        assert bind(reads, replace(fact, owner=peer), snap).gap == "invalid"
        assert bind(reads, replace(fact, targets=(peer,)), snap).gap == "conflict"
        assert bind(reads, fact, replace(snap, generation="b")).gap == "stale"

        # Give the use the caller's indexed identity and an exact enclosing span.
        use = tree.root_node.descendant_for_byte_range(site.start, site.end)
        assert use and use.parent and use.parent.child_by_field_name("name") is None
        fake = replace(
            caller, name="leaf", start_byte=use.parent.start_byte, end_byte=use.parent.end_byte
        )
        forged = replace(fact, owner=site)
        query = f"({use.parent.type} ({use.type}) @name) @definition.{caller.kind.value}\n"
        with patch("synapse.core.indexing.parser.load_query", return_value=query):
            assert not bind(reads, forged, snap).call_site
        with patch.object(
            reads, "list_symbols_for_file", return_value=[fake, rows["leaf"]]
        ) as lookup:
            assert bind(reads, forged, snap).gap == "invalid"
            assert bind(reads, replace(fact, targets=(site,)), snap).gap == "invalid"
            cursor = QueryCursor(Query(tree.language, query * 2))
            assert len(cursor.matches(use.parent)) == 2
            with patch("synapse.core.indexing.parser.load_query", return_value=query * 2):
                assert bind(reads, forged, snap).gap == "invalid"
            other = replace(fake, id=rows["peer"].id)
            with patch("synapse.core.indexing.parser.load_query", return_value=query):
                synthetic = bind(reads, forged, snap)
                assert bind(reads, replace(fact, targets=(site,)), snap).gap == "invalid"
                lookup.return_value = [other, rows["leaf"]]
                assert not bind(reads, forged, snap).call_site
            lookup.return_value = [fake, other, rows["leaf"]]
            duplicate = bind(reads, forged, snap)
            assert duplicate.gap in ("invalid", "ambiguous") and not duplicate.handle
            assert not duplicate.call_site
            print(file, "synthetic edge", bool(synthetic.call_site), "duplicate", duplicate.gap)
