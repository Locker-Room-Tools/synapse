"""Cross-check one SCIP reference against rust-analyzer's build-specific call hierarchy."""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from tree_sitter import Node, Parser

from synapse.core.index import hash_source
from synapse.core.languages import get_installed_language
from synapse.core.semantics.evidence import Evidence, Location, Snapshot


def _same(a: Location, b: Location) -> bool:
    return (a.file, a.start, a.end) == (b.file, b.start, b.end)


def _direct_call(site: Node, owner: Location) -> bool:
    node = site
    parent = node.parent
    if (
        parent
        and parent.type in ("scoped_identifier", "field_expression")
        and parent.named_children[-1] == node
    ):
        node = parent
        parent = node.parent
    if (
        parent
        and parent.type == "generic_function"
        and parent.child_by_field_name("function") == node
    ):
        node = parent
        parent = node.parent
    if (
        not parent
        or parent.type != "call_expression"
        or parent.child_by_field_name("function") != node
    ):
        return False
    while parent:
        if parent.type in (
            "closure_expression",
            "const_item",
            "static_item",
            "async_block",
            "const_block",
        ):
            return False
        if parent.type == "function_item":
            name = parent.child_by_field_name("name")
            return name is not None and (name.start_byte, name.end_byte) == (owner.start, owner.end)
        parent = parent.parent
    return False


def rust_call(
    fact: Evidence,
    snapshot: Snapshot,
    sources: Mapping[str, bytes],
    *,
    owner: Location | None,
    outgoing: Sequence[tuple[Location, Location | None]],
    inactive: Sequence[Location],
) -> Evidence:
    """Only explicit inactive diagnostics are negative evidence. Missing calls stay unknown."""
    if (
        fact.snapshot != snapshot
        or fact.role != "reference"
        or snapshot.provider != "rust-analyzer"
    ):
        raise ValueError("Expected a rust-analyzer reference from the same snapshot")
    site = fact.site
    hashes = dict(snapshot.hashes)
    for loc in (site, *fact.targets):
        raw = sources[loc.file]
        if hash_source(raw) != hashes[loc.file] or not 0 <= loc.start < loc.end <= len(raw):
            raise ValueError("Invalid Rust source or range")
    parser = Parser(get_installed_language("rust"))
    raw = sources[site.file]
    node = parser.parse(raw).root_node.descendant_for_byte_range(site.start, site.end)
    if not node or (node.start_byte, node.end_byte) != (site.start, site.end):
        return fact
    # LSP can cover the full path (simd::match_uri_vectored), SCIP only the name.
    spans = {(site.start, site.end)}
    if (
        node.parent
        and node.parent.type == "scoped_identifier"
        and node.parent.child_by_field_name("name") == node
    ):
        spans.add((node.parent.start_byte, node.parent.end_byte))
    calls = [
        dest for use, dest in outgoing if use.file == site.file and (use.start, use.end) in spans
    ]
    if any(
        r.file == site.file and 0 <= r.start <= site.start and site.end <= r.end <= len(raw)
        for r in inactive
    ):
        return fact if calls else replace(fact, role="inactive", targets=())
    if not owner or owner.file != site.file or len(calls) != 1 or len(fact.targets) != 1:
        return fact
    (target,) = fact.targets
    if calls[0] is None or not _same(target, calls[0]):
        return fact
    if not _direct_call(node, owner):
        return fact
    node = parser.parse(sources[target.file]).root_node.descendant_for_byte_range(
        target.start, target.end
    )
    if (
        not node
        or not node.parent
        or node.parent.type not in ("function_item", "function_signature_item")
        or node.parent.child_by_field_name("name") != node
        or (node.start_byte, node.end_byte) != (target.start, target.end)
    ):
        return fact
    enclosing = node.parent.parent
    container = enclosing.parent if enclosing and enclosing.type == "declaration_list" else None
    if container and container.type == "trait_item":
        return replace(fact, role="declaration")
    if node.parent.type == "function_signature_item":
        return fact
    if container and container.child_by_field_name("trait"):
        return replace(fact, role="candidate")
    return replace(fact, role="call", owner=owner)
