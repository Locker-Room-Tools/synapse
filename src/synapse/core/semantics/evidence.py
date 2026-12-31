"""Local declaration evidence shared by batch and point adapters."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from tree_sitter import Parser

from synapse.core.index import ReadProjections, hash_source, symbol_handle
from synapse.core.indexing import captures_owner_name
from synapse.core.languages import (
    GrammarNotInstalledError,
    get_installed_language,
    to_treesitter_name,
)
from synapse.core.models import Relation, Symbol, SymbolKind

type Role = Literal[
    "reference", "declaration", "type", "candidate", "alternative", "call", "inactive"
]
type Gap = Literal[
    "unavailable",
    "stale",
    "ambiguous",
    "invalid",
    "conflict",
    "unsupported",
    "unverified-site",
    "inactive-site",
]


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Identity captured before analysis. The generation includes external dependencies."""

    root: Path
    provider: str
    version: str
    build: str
    generation: str
    hashes: tuple[tuple[str, str], ...]

    @classmethod
    def capture(
        cls,
        root: Path,
        sources: Mapping[str, bytes],
        *,
        provider: str,
        version: str,
        build: str,
        generation: str,
    ) -> "Snapshot":
        if not all((provider, version, build, generation, sources)):
            raise ValueError("Incomplete backend snapshot")
        hashes = tuple(sorted((path, hash_source(raw)) for path, raw in sources.items()))
        return cls(root.resolve(strict=True), provider, version, build, generation, hashes)


@dataclass(frozen=True, slots=True)
class BatchManifest:
    """Associate the digest of a completed artifact with its producer's input snapshot."""

    snapshot: Snapshot
    digest: str


@dataclass(frozen=True, slots=True)
class Location:
    """Project-relative half-open UTF-8 bytes plus the provider's original coordinates."""

    file: str
    start: int
    end: int
    original: tuple[int, ...]


def utf16_location(value: object, sources: Mapping[str, str], strip_bom: bool) -> Location:
    if not isinstance(value, dict):
        raise ValueError("Invalid UTF-16 location")
    file, start, end = value.get("file"), value.get("start"), value.get("end")
    if not isinstance(file, str) or file not in sources:
        raise ValueError("Unknown UTF-16 input")
    text = sources[file]
    bom = strip_bom and text.startswith("\ufeff")
    raw = (text[1:] if bom else text).encode("utf-16-le")
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(raw) // 2:
        raise ValueError("Invalid UTF-16 span")

    def offset(pos: int) -> int:
        return (3 if bom else 0) + len(raw[: 2 * pos].decode("utf-16-le").encode())

    return Location(file, offset(start), offset(end), (start, end))


@dataclass(frozen=True, slots=True)
class Evidence:
    snapshot: Snapshot
    site: Location
    role: Role
    symbol: str
    targets: tuple[Location, ...]
    owner: Location | None = None
    shared_body: Location | None = None


@dataclass(frozen=True, slots=True)
class Binding:
    """A location match never authorizes a graph edge or proves active code."""

    handle: str | None = None
    role: Role | None = None
    gap: Gap | None = None
    owner_handle: str | None = None
    call_site: Relation | None = None
    source_owner: Symbol | None = None


def _shared_body(
    reads: ReadProjections, fact: Evidence, owner: Symbol, source: bytes, row: Relation | None
) -> Symbol | None:
    """Verify the physical block attached to the alternate signature by the structural parser."""
    body = fact.shared_body
    if (
        not body
        or fact.snapshot.provider != "Roslyn"
        or owner.language != "csharp"
        or owner.kind != SymbolKind.METHOD
        or not row
        or not row.from_symbol_id
        or body.file != owner.file_path
        or not owner.end_byte < body.start < fact.site.start
        or not fact.site.end < body.end <= len(source)
    ):
        return None
    alternate = reads.get_symbols_by_ids([row.from_symbol_id]).get(row.from_symbol_id)
    if (
        not alternate
        or alternate.file_path != owner.file_path
        or alternate.container_id != owner.container_id
        or alternate.name != owner.name
        or alternate.kind != owner.kind
        or alternate.end_byte != body.end
        or source[owner.end_byte : alternate.start_byte].strip() != b"#else"
    ):
        return None
    tree = Parser(get_installed_language("csharp")).parse(source)
    block = tree.root_node.descendant_for_byte_range(body.start, body.end)
    method = block.parent if block else None
    if (
        not block
        or block.type != "block"
        or not method
        or method.type != "method_declaration"
        or method.start_byte != alternate.start_byte
        or method.child_by_field_name("body") != block
        or (block.start_byte, block.end_byte) != (body.start, body.end)
        or not (parameters := method.child_by_field_name("parameters"))
        or source[parameters.end_byte : body.start].strip() != b"#endif"
    ):
        return None
    return replace(
        owner,
        start_byte=body.start,
        end_byte=body.end,
        start_line=block.start_point.row + 1,
        end_line=block.end_point.row + 1,
    )


def bind(reads: ReadProjections, fact: Evidence, current: Snapshot | None) -> Binding:
    if current != fact.snapshot:
        return Binding(gap="stale")
    if fact.role == "inactive" and fact.targets:
        return Binding(gap="invalid")
    call_syntax = fact.role == "call" or (
        fact.snapshot.provider == "TypeScript" and fact.role == "declaration"
    )
    if call_syntax and (fact.owner is None or fact.owner.file != fact.site.file):
        return Binding(gap="invalid")
    if not fact.targets and fact.role != "inactive":
        return Binding(gap="unavailable")
    if len(fact.targets) > 1:
        return Binding(gap="ambiguous")
    snapshot = fact.snapshot
    hashes = dict(snapshot.hashes)
    locations = (fact.site, *fact.targets)
    indexed = reads.content_hashes_by_path([loc.file for loc in locations])
    data: dict[str, bytes] = {}
    for loc in locations:
        file = loc.file
        if file not in hashes or file not in indexed:
            return Binding(gap="unavailable")
        if indexed[file] != hashes[file]:
            return Binding(gap="stale")
        if file not in data:
            try:
                path = (snapshot.root / file).resolve(strict=True)
                if path.relative_to(snapshot.root).as_posix() != file:
                    return Binding(gap="invalid")
                data[file] = path.read_bytes()
            except (OSError, ValueError, RuntimeError):
                return Binding(gap="stale")
            if hash_source(data[file]) != hashes[file]:
                return Binding(gap="stale")
        if not 0 <= loc.start < loc.end <= len(data[file]):
            return Binding(gap="invalid")
    if fact.role == "inactive":
        return Binding(gap="inactive-site")
    (target,) = fact.targets
    symbol = _declaration(
        reads,
        target,
        data[target.file],
        callable_name=fact.role == "call" and snapshot.provider in ("kotlinc", "jvm-bytecode"),
    )
    if isinstance(symbol, Binding):
        return symbol
    owner_handle = None
    call_site = None
    source_owner = None
    row = None
    if fact.role in ("reference", "declaration", "call"):
        source = data[fact.site.file]
        offset = fact.site.start
        line = source.count(b"\n", 0, offset) + 1
        column = offset - source.rfind(b"\n", 0, offset)
        if call_syntax and fact.owner is not None:
            owner = _declaration(reads, fact.owner, source, callable_name=True)
            if isinstance(owner, Binding):
                return owner
            row = reads.reference_at(fact.site.file, line, column)
            if not owner.start_byte <= fact.site.start < fact.site.end <= owner.end_byte:
                source_owner = _shared_body(reads, fact, owner, source, row)
                if source_owner is None or row is None:
                    return Binding(gap="invalid")
                row = replace(row, from_symbol_id=owner.id)
            owner_handle = symbol_handle(owner.id)
        creation = row is not None and row.usage_kind == "object-creation"
        if row and creation != (symbol.kind == SymbolKind.CONSTRUCTOR):
            return Binding(gap="invalid")
        # A unique creation site may identify the type before overload selection.
        if reads.conflicting_reference(fact.site.file, line, column, symbol.id) and not (
            creation and row and symbol.container_id and row.to_symbol_id == symbol.container_id
        ):
            return Binding(gap="conflict")
        if row and row.from_symbol_id and symbol_handle(row.from_symbol_id) == owner_handle:
            # The indexed row supplies the site identity, never the provider's resolution.
            call_site = replace(
                row,
                to_symbol_id=symbol.id,
                to_file_path=symbol.file_path,
                source=snapshot.provider,
                resolution=None,
                usage_kind="object-creation" if creation else "invocation",
            )
    return Binding(
        call_site=call_site,
        source_owner=source_owner,
        handle=symbol_handle(symbol.id),
        role=fact.role,
        owner_handle=owner_handle,
        gap="unverified-site" if fact.role == "reference" else None,
    )


def _declaration(
    reads: ReadProjections, target: Location, raw: bytes, *, callable_name: bool = False
) -> Symbol | Binding:
    if not 0 <= target.start < target.end <= len(raw):
        return Binding(gap="invalid")

    matches = [
        s
        for s in reads.list_symbols_for_file(target.file)
        if s.start_byte <= target.start
        and target.end <= s.end_byte
        and s.name.encode() == raw[target.start : target.end]
    ]
    if not matches:
        return Binding(gap="unavailable")
    if len({s.language for s in matches}) != 1:
        return Binding(gap="ambiguous")
    # A recursive use can have the right spelling inside the right declaration.
    try:
        tree = Parser(get_installed_language(to_treesitter_name(matches[0].language))).parse(raw)
    except GrammarNotInstalledError:
        return Binding(gap="unsupported")
    node = tree.root_node.descendant_for_byte_range(target.start, target.end)
    if (
        node is None
        or node.parent is None
        or (node.start_byte, node.end_byte) != (target.start, target.end)
    ):
        return Binding(gap="invalid")
    # A same-name container can enclose the declaration (package main and func main).
    declaration = node.parent
    outer = declaration.parent
    direct_function = (
        matches[0].language in {"c", "cpp"}
        and declaration.type == "function_declarator"
        and declaration.child_by_field_name("declarator") == node
        and outer is not None
        and outer.type == "function_definition"
        and outer.child_by_field_name("declarator") == declaration
    )
    lua_method = (
        matches[0].language == "lua"
        and declaration.type == "dot_index_expression"
        and declaration.child_by_field_name("field") == node
        and outer is not None
        and outer.type == "function_declaration"
        and outer.child_by_field_name("name") == declaration
    )
    if (direct_function or lua_method) and outer is not None:
        declaration = outer
    if (
        matches[0].language in {"typescript", "tsx", "javascript"}
        and declaration.type == "variable_declarator"
        and declaration.parent is not None
        and declaration.parent.type == "lexical_declaration"
    ):
        # The index anchors a variable at its enclosing lexical declaration.
        declaration = declaration.parent
    span = declaration.start_byte, declaration.end_byte
    if matches[0].language == "dart":
        if declaration.type != "function_signature" or outer is None or outer.type != "program":
            return Binding(gap="invalid")
        body = declaration.next_named_sibling
        while body and body.type == "comment":
            body = body.next_named_sibling
        if not body or body.type != "function_body":
            return Binding(gap="invalid")
        span = declaration.start_byte, body.end_byte
    exact = [s for s in matches if (s.start_byte, s.end_byte) == span]
    if not exact:
        return Binding(gap="invalid")
    if len(exact) != 1:
        return Binding(gap="ambiguous")
    field = node.parent.child_by_field_name("name")
    if direct_function or lua_method or field == node:
        return exact[0]
    if (
        callable_name
        and field is None
        and len(matches) == 1
        and captures_owner_name(tree, exact[0], node)
    ):
        return exact[0]
    return Binding(gap="invalid")
