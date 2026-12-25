"""Call owners without a grammar name field still require an exact declaration."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from tree_sitter import Parser

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.languages import get_installed_language, load_query
from synapse.core.semantics import Evidence, Location, Snapshot, bind
from synapse.core.workspace import db_file_path


def test_fieldless_owner_requires_the_captured_declaration(tmp_path: Path) -> None:
    kotlin = b"""fun quote(s: String): Int {
    val quote = s
    return Rates.price(quote)
}
fun quote(i: Int): Int = quote(i.toString())
class Box {
    fun total(s: String): Int = Rates.price(s)
}
"""
    java = b"class Rates { static int price(String s) { return 1; } }"
    sources = {"Parcel.kt": kotlin, "Rates.java": java}
    for path, data in sources.items():
        (tmp_path / path).write_bytes(data)
    assert not index_workspace(tmp_path).failed_files
    snap = Snapshot.capture(
        tmp_path, sources, provider="fixture", version="1", build="jvm", generation="a"
    )

    def token(text: bytes, name: bytes) -> Location:
        start = kotlin.index(text) + text.index(name)
        return Location("Parcel.kt", start, start + len(name), ())

    owner = token(b"fun quote(s", b"quote")
    node = (
        Parser(get_installed_language("kotlin"))
        .parse(kotlin)
        .root_node.descendant_for_byte_range(owner.start, owner.end)
    )
    assert node and node.parent and node.parent.child_by_field_name("name") is None
    assert (node.start_byte, node.end_byte) == (owner.start, owner.end)
    start = java.index(b"price")
    dest = Location("Rates.java", start, start + 5, ())
    fact = Evidence(snap, token(b"price(quote)", b"price"), "call", "Rates.price", (dest,), owner)
    with SymbolIndex(db_file_path(tmp_path), read_only=True).read_session() as reads:
        symbols = {s.start_line: s for s in reads.list_symbols_for_file("Parcel.kt")}
        for candidate, line in (
            (fact, 1),
            (
                replace(
                    fact, owner=token(b"fun total", b"total"), site=token(b"price(s)", b"price")
                ),
                7,
            ),
        ):
            result = bind(reads, candidate, snap)
            assert result.call_site and result.call_site.from_symbol_id == symbols[line].id
            assert result.owner_handle == symbol_handle(symbols[line].id)
        for forged in (
            token(b"val quote", b"quote"),
            token(b"price(quote)", b"quote"),
            token(b"quote(i.toString", b"quote"),
            token(b"fun quote(i", b"quote"),
            token(b"fun total", b"total"),
            replace(owner, end=owner.end - 1),
            dest,
        ):
            assert not bind(reads, replace(fact, owner=forged), snap).call_site
        assert not bind(
            reads,
            replace(fact, site=token(b"price(s)", b"price"), owner=token(b"class Box", b"Box")),
            snap,
        ).call_site
        assert bind(reads, replace(fact, targets=(owner,)), snap).gap == "invalid"
        assert bind(reads, fact, replace(snap, generation="b")).gap == "stale"
        query = load_query("kotlin", "symbols")
        for broken in (
            query + "\n" + query,
            query.replace("@name", "@other"),
            query.replace("definition.function", "definition.method"),
        ):
            with patch("synapse.core.indexing.parser.load_query", return_value=broken):
                assert bind(reads, fact, snap).gap == "invalid"
