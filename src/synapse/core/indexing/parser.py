"""Tree-sitter parsing into normalized symbols."""

import re
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from heapq import heappop, heappush
from pathlib import Path
from typing import Literal

from tree_sitter import Language, Node, Parser, Query, QueryCursor, Tree

from synapse.core.indexing.conditional_recovery import recover_functions
from synapse.core.indexing.go_package import PackageFile, package_file
from synapse.core.indexing.local_calls import local_function_targets, ordered_function_targets
from synapse.core.indexing.module_calls import (
    ImportedCall,
    ModuleBindings,
    _collect_bindings,
    module_query_text,
)
from synapse.core.indexing.resolution import (
    MethodCall,
    ResolutionFacts,
    ResolvedReference,
    resolve_constructor,
    resolve_method_call,
    resolve_name_only,
    resolve_reference,
)
from synapse.core.indexing.rust_modules import RustModule, rust_module
from synapse.core.languages import (
    LANGUAGES,
    ReferenceSyntax,
    name_separator,
    to_treesitter_name,
    uses_uppercase_constants,
)
from synapse.core.languages import (
    file_scoped_container_types as get_file_scoped_container_types,
)
from synapse.core.languages import reference_syntax as get_reference_syntax
from synapse.core.languages.grammars import get_installed_language
from synapse.core.languages.queries import load_query
from synapse.core.models import (
    Confidence,
    Relation,
    RelationKind,
    ResolutionMethod,
    Symbol,
    SymbolKind,
)

# Bump whenever shared reference-extraction or resolution semantics change for any
# language (query capture labels, usage-kind mapping, or call classification); feeds
# the index-content fingerprint that invalidates stale relation rows.
REFERENCE_EXTRACTOR_VERSION = 29


@dataclass(slots=True)
class _ExtractedSymbol:
    language: str
    kind: SymbolKind
    native_kind: str
    name: str
    file_path: str
    declaration_line: int
    start_line: int
    end_line: int
    start_byte: int
    end_byte: int
    signature: str | None
    owner: str | None = None
    container_index: int | None = None
    qualified_name: str | None = None


@dataclass(frozen=True, slots=True)
class TypeBinding:
    """One name bound over a byte range, with type evidence when the syntax gives any.

    `type_name` is None for bindings that prove no type (untyped assignments and
    parameters, `def` statements); they still shadow the name. `annotated` is True
    only when the type came from an explicit annotation rather than a constructor
    call. The frame range is the nearest real variable frame (function/module), which
    tells conditional rebinding apart from a genuinely separate nested scope.
    """

    name: str
    type_name: str | None
    scope_start_byte: int
    scope_end_byte: int
    annotated: bool = False
    frame_start_byte: int = 0
    frame_end_byte: int = 0
    # True only for untyped parameter-list bindings: a parameter *introduces* the
    # name, so it never counts as a local reassignment of `self`/`cls`.
    parameter: bool = False
    local_function: Symbol | None = None
    type_arity: int = 0
    element: tuple[str, int] | None = None
    iterable: str | None = None
    member_initializer: tuple[str, str, int] | None = None

    @property
    def evidence(
        self,
    ) -> tuple[str | None, int, tuple[str, int] | None, str | None, tuple[str, str, int] | None]:
        return self.type_name, self.type_arity, self.element, self.iterable, self.member_initializer


@dataclass(frozen=True, slots=True)
class FileScope:
    """Per-file syntactic facts a structural resolver may rely on.

    Bindings without type evidence still shadow outer declarations.
    """

    namespaces: tuple[tuple[str, int, int], ...] = ()
    imported_namespaces: tuple[str, ...] = ()
    using_scopes: tuple[tuple[str | None, int, int], ...] = ()
    aliases: tuple[tuple[str, str], ...] = ()
    bindings: tuple[TypeBinding, ...] = ()
    # Same-file callables with an explicit, resolvable return annotation, so a
    # factory-call receiver can be typed. Conflicting duplicate names are dropped.
    return_types: tuple[tuple[str, str], ...] = ()
    # Receiver spellings denoting the enclosing type (from the language syntax);
    # carried per file so the reconcile path needs no extra wiring.
    self_receivers: tuple[str, ...] = ()
    identifier_escape: str = ""

    module: ModuleBindings | None = None
    package: PackageFile | None = None
    rust: RustModule | None = None

    _by_name: dict[str, list[TypeBinding]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        for binding in self.bindings:
            name = binding.name.removeprefix(self.identifier_escape)
            group = self._by_name.setdefault(name, [])
            group.append(binding)
            if name != binding.name:
                self._by_name[binding.name] = group

    def return_type_of(self, callable_name: str) -> str | None:
        """Return the explicit annotated return type of a same-file callable."""
        for name, type_name in self.return_types:
            if name == callable_name:
                return type_name
        return None

    def namespace_at(self, start_byte: int) -> str | None:
        """Return the innermost namespace covering a byte offset."""
        covering = [
            (name, end - start)
            for name, start, end in self.namespaces
            if start <= start_byte <= end
        ]
        if not covering:
            return None
        return min(covering, key=lambda entry: entry[1])[0]

    def imports_at(self, position: int) -> tuple[str, ...]:
        """Only unconditional namespace imports in the containing block qualify."""
        names = []
        for name, start, end in self.using_scopes:
            if start <= position < end:
                if name is None:
                    return ()
                names.append(name)
        return tuple(names)

    def declared_type_at(self, name: str, start_byte: int) -> TypeBinding | None:
        """Return the typed binding of `name` in the innermost scope covering an offset.

        The proof is conservative: it fails whenever any other binding for the name
        could change what the name holds at the use site — a different-or-untyped
        binding at the same scope span, or any rebinding in a scope nested inside the
        proving scope within the same frame (a conditional/loop body is not a real
        frame, so a rebinding there may have executed before the use).
        """
        bindings = self._by_name.get(name)
        if not bindings:
            return None
        covering = [
            binding
            for binding in bindings
            if binding.scope_start_byte <= start_byte <= binding.scope_end_byte
        ]
        if not covering:
            return None
        # Inner scopes shadow outer ones; this is language semantics, not proximity.
        innermost = min(
            covering,
            key=lambda binding: binding.scope_end_byte - binding.scope_start_byte,
        )
        if (
            innermost.type_name is None
            and not innermost.iterable
            and not innermost.member_initializer
        ):
            return None
        span = (innermost.scope_start_byte, innermost.scope_end_byte)
        if any(
            (binding.scope_start_byte, binding.scope_end_byte) == span
            and binding.evidence != innermost.evidence
            for binding in covering
        ):
            return None
        for binding in bindings:
            if binding is innermost:
                continue
            nested = (
                binding.scope_start_byte >= span[0]
                and binding.scope_end_byte <= span[1]
                and (binding.scope_start_byte, binding.scope_end_byte) != span
            )
            same_frame = (
                binding.frame_start_byte == innermost.frame_start_byte
                and binding.frame_end_byte == innermost.frame_end_byte
            )
            if nested and same_frame and binding.evidence != innermost.evidence:
                return None
        return innermost

    def indexed_property(
        self, receiver: str, position: int, caller: Symbol | None
    ) -> tuple[str, str] | None:
        """Trace a simple integer subscript to an unshadowed field.property initializer."""
        match = re.fullmatch(r"(\w+)\[(?:[0-9]+|([a-zA-Z_]\w*)(?:\+\+)?)\]", receiver)
        if not match:
            return None
        if match[2]:
            index = self.declared_type_at(match[2], position)
            if not index or index.type_name != "int":
                return None
        binding = self.declared_type_at(match[1], position)
        if (
            not binding
            or not binding.member_initializer
            or not caller
            or caller.kind != SymbolKind.METHOD
            or caller.start_byte != binding.frame_start_byte
        ):
            return None
        root, member, start = binding.member_initializer
        if start >= position or self.binds_name_at(root, start):
            return None
        return root, member

    def local_function_at(self, name: str, position: int) -> Symbol | None:
        """A block-local function is callable before its declaration, unless shadowed."""
        covering = [
            binding
            for binding in self._by_name.get(name, ())
            if binding.scope_start_byte <= position < binding.scope_end_byte
        ]
        return covering[0].local_function if len(covering) == 1 else None

    def binds_name_at(self, name: str, start_byte: int) -> bool:
        """Return whether any binding (typed or not) covers the offset for this name."""
        return any(
            binding.scope_start_byte <= start_byte <= binding.scope_end_byte
            for binding in self._by_name.get(name, ())
        )

    def rebinds_name_at(self, name: str, start_byte: int) -> bool:
        """Return whether a non-parameter binding covers the offset for this name.

        A parameter introduces the name, so only assignments count as evidence that
        a conventional receiver spelling (`self`, `cls`) no longer holds the instance.
        """
        return any(
            not binding.parameter
            and binding.scope_start_byte <= start_byte <= binding.scope_end_byte
            for binding in self._by_name.get(name, ())
        )


@dataclass(frozen=True, slots=True)
class RawReference:
    name: str
    start_line: int
    # 1-based byte offset within the line (tree-sitter column).
    start_byte_col: int
    start_byte: int
    file_path: str
    language: str
    # None for usages outside any indexed declaration (C# top-level statements).
    from_symbol: Symbol | None = None
    usage_kind: str | None = None
    # Full dotted name the identifier belongs to, e.g. `Overlock.Api.Servers.Server`.
    qualified_text: str | None = None
    # Receiver of a member access, e.g. `dbContext` in `dbContext.Servers`.
    receiver_text: str | None = None
    # When the receiver is itself a call, the called function's dotted name
    # (`factory` in `factory(...).method()`); receiver_text stays None then.
    receiver_call: str | None = None
    # True only when a `self`/`cls`-spelled receiver is structurally the first
    # parameter of a non-static enclosing callable; spelling alone proves nothing.
    receiver_is_self: bool = False
    external_member_call: bool = False
    self_member_call: bool = False
    lexical_lookup: bool = False
    method_call: MethodCall | None = None
    local_target_id: str | None = None
    constructor_arguments: int | None = None


@dataclass(frozen=True, slots=True)
class ParsedSource:
    """Symbols and raw references extracted from one parsed syntax tree."""

    symbols: list[Symbol]
    references: list[RawReference]
    scope: FileScope = FileScope()


_CAPTURE_KIND_MAP = {
    "class": SymbolKind.CLASS,
    "constant": SymbolKind.CONSTANT,
    "constructor": SymbolKind.CONSTRUCTOR,
    "enum": SymbolKind.ENUM,
    "field": SymbolKind.FIELD,
    "function": SymbolKind.FUNCTION,
    "import": SymbolKind.IMPORT,
    "interface": SymbolKind.INTERFACE,
    "method": SymbolKind.METHOD,
    "module": SymbolKind.MODULE,
    "namespace": SymbolKind.NAMESPACE,
    "package": SymbolKind.PACKAGE,
    "property": SymbolKind.PROPERTY,
    "record": SymbolKind.RECORD,
    "struct": SymbolKind.STRUCT,
    "type": SymbolKind.TYPE,
    "variable": SymbolKind.VARIABLE,
}


def _capture_kind_to_symbol_kind(
    capture_name: str,
    symbol_name: str,
    *,
    uppercase_constants: bool,
) -> SymbolKind:
    raw_kind = capture_name.removeprefix("definition.")
    try:
        symbol_kind = _CAPTURE_KIND_MAP[raw_kind]
    except KeyError as exc:
        msg = f"Unsupported symbol capture kind: {capture_name}"
        raise ValueError(msg) from exc
    if (
        uppercase_constants
        and symbol_kind in {SymbolKind.FIELD, SymbolKind.VARIABLE}
        and symbol_name.isupper()
    ):
        return SymbolKind.CONSTANT
    return symbol_kind


def _decode_node_text(source_bytes: bytes, start_byte: int, end_byte: int) -> str:
    return source_bytes[start_byte:end_byte].decode("utf-8", errors="replace")


def _signature_for_range(source_bytes: bytes, start_byte: int, end_byte: int) -> str | None:
    newline = source_bytes.find(b"\n", start_byte, end_byte)
    snippet = _decode_node_text(source_bytes, start_byte, newline if newline >= 0 else end_byte)
    first_line = snippet.splitlines()[0].strip() if snippet else ""
    return first_line or None


def _assign_containers(items: list[_ExtractedSymbol]) -> None:
    # Sorted by start, longest first on ties. Crossing ranges can coexist
    # (e.g. widened declarations), so a single stack top is insufficient.
    active: list[int] = []
    for index, item in enumerate(items):
        active = [i for i in active if items[i].end_byte >= item.start_byte]
        best = None
        for i in active:
            candidate = items[i]
            if candidate.end_byte < item.end_byte or (
                candidate.start_byte == item.start_byte and candidate.end_byte == item.end_byte
            ):
                continue
            width = candidate.end_byte - candidate.start_byte
            if best is None or width < best:
                item.container_index = i
                best = width
        active.append(index)


def _qualified_name(items: list[_ExtractedSymbol], index: int, separator: str = ".") -> str:
    item = items[index]
    if item.qualified_name is not None:
        return item.qualified_name
    name = f"{item.owner}{separator}{item.name}" if item.owner else item.name
    if item.container_index is not None:
        container_name = _qualified_name(items, item.container_index, separator)
        name = f"{container_name}{separator}{name}"
    item.qualified_name = name
    return item.qualified_name


def _symbol_id(item: _ExtractedSymbol) -> str:
    identity_name = item.qualified_name or item.name
    return f"{item.language}:{item.file_path}:{item.kind}:{identity_name}:{item.declaration_line}"


def _stored_file_path(path: Path, workspace_root: Path | None) -> str:
    if workspace_root is not None:
        absolute_root = workspace_root.absolute()
        absolute_path = path.absolute()
        if absolute_path.is_relative_to(absolute_root):
            return absolute_path.relative_to(absolute_root).as_posix()
    return path.as_posix()


def _enclosing_symbols(
    symbols: Sequence[Symbol], spans: Sequence[tuple[int, int]]
) -> Iterator[Symbol | None]:
    """Sweep ordered usages, preserving input order for equal-width declarations."""
    if not spans:
        return
    ordered = sorted(enumerate(symbols), key=lambda pair: pair[1].start_byte)
    active: list[tuple[int, int, int]] = []
    cursor = 0
    for start, _ in spans:
        while cursor < len(ordered) and ordered[cursor][1].start_byte <= start:
            index, symbol = ordered[cursor]
            cursor += 1
            if symbol.end_byte >= start:
                heappush(active, (symbol.end_byte - symbol.start_byte, index, symbol.end_byte))
        while active and active[0][2] < start:
            heappop(active)
        yield symbols[active[0][1]] if active else None


def _symbol_query_predicate(
    predicate: str,
    args: list[tuple[str, Literal["capture", "string"]]],
    pattern_index: int,
    captures: dict[str, list[Node]],
) -> bool:
    if predicate != "nearest-ancestor-is?":
        return True
    # The first type is the required scope. The remaining types are scope boundaries.
    capture, required_type = args[0][0], args[1][0]
    scope_types = {value for value, _ in args[1:]}
    for node in captures[capture]:
        ancestor = node.parent
        while ancestor is not None and ancestor.type not in scope_types:
            ancestor = ancestor.parent
        if ancestor is None or ancestor.type != required_type:
            return False
    return True


@lru_cache(maxsize=128)
def _compiled_query(language: Language, query_text: str) -> Query:
    """Share the compiled pattern across extractions; each traversal owns its cursor."""
    return Query(language, query_text)


def captures_owner_name(tree: Tree, symbol: Symbol, name: Node) -> bool:
    """Verify one fieldless callable name with the indexer's scoped declaration query."""
    parent = name.parent
    if (
        parent is None
        or parent.has_error
        or symbol.kind not in (SymbolKind.FUNCTION, SymbolKind.METHOD)
    ):
        return False
    cursor = QueryCursor(_compiled_query(tree.language, load_query(symbol.language, "symbols")))
    cursor.set_byte_range(name.start_byte, name.end_byte)
    pairs = [
        (key, nodes, group.get("name"))
        for _, group in cursor.matches(tree.root_node, _symbol_query_predicate)
        for key, nodes in group.items()
        if key.startswith("definition.") and parent in nodes
    ]
    return not cursor.did_exceed_match_limit and pairs == [
        (f"definition.{symbol.kind.value}", [parent], [name])
    ]


type _Matches = list[tuple[int, dict[str, list[Node]]]]


@lru_cache(maxsize=128)
def _combined_query(
    grammar: Language, symbols: str, references: str, syntax: ReferenceSyntax | None, module: str
) -> tuple[Query, int, int, int]:
    """Collect declarations, usages, scope nodes and module bindings in one cursor traversal."""
    scope_types: set[str] = set()
    if syntax is not None:
        scope_types.update(
            syntax.namespace_types,
            syntax.import_types,
            syntax.alias_import_types,
            syntax.untyped_binder_types,
            syntax.callable_types,
            syntax.parameter_list_types,
            syntax.binder_types,
            syntax.declarator_parent_types,
        )
    text = symbols + "\n" + references
    if scope_types:
        # A single shallow pattern matches in preorder, including nested binders.
        kinds = " ".join(f"({kind})" for kind in sorted(scope_types))
        text += f"\n[{kinds}] @scope"
    query = _compiled_query(grammar, text + "\n" + module if module else text)

    def first_pattern_after(prefix: str) -> int:
        boundary = len(prefix.encode())
        return next(
            (i for i in range(query.pattern_count) if query.start_byte_for_pattern(i) >= boundary),
            query.pattern_count,
        )

    module_start = first_pattern_after(text) if module else query.pattern_count
    scope_start = module_start - 1 if scope_types else module_start
    return query, first_pattern_after(symbols), scope_start, module_start


def _reference_query(language: str) -> str:
    try:
        return load_query(language, "references")
    except FileNotFoundError:
        return ""


def _declaration_owner(captures: dict[str, list[Node]], source: bytes) -> str | None:
    """Qualify out-of-line members without inventing containment ranges."""
    if base := captures.get("owner.base"):
        node = base[0]
        while node.named_child_count:
            child = next((child for child in node.named_children if not child.is_extra), None)
            if child is None:
                break
            node = child
        return _node_text(source, node)
    if owner := captures.get("owner"):
        name = " ".join(_node_text(source, owner[0]).split())
        if trait := captures.get("trait"):
            contract = " ".join(_node_text(source, trait[0]).split())
            return f"<{name} as {contract}>"
        return name
    return None


def _extract_symbols(
    path: Path,
    language: str,
    source_bytes: bytes,
    matches: _Matches,
    workspace_root: Path | None,
) -> list[Symbol]:
    stored_file_path = _stored_file_path(path, workspace_root)
    separator = name_separator(language)
    uppercase_constants = uses_uppercase_constants(language)
    file_scoped_types = get_file_scoped_container_types(language)
    prefix_field = LANGUAGES[language].signature_prefix_field

    if any("recover.conditional" in m for _, m in matches):
        grammar = get_installed_language(to_treesitter_name(language))
        query = _compiled_query(grammar, load_query(language, "symbols"))
        matches = matches + recover_functions(source_bytes, grammar, query, matches)

    extracted: list[_ExtractedSymbol] = []
    for _, captures in matches:
        definition_capture = next(
            (capture_name for capture_name in captures if capture_name.startswith("definition.")),
            None,
        )
        name_nodes = captures.get("name")
        if definition_capture is None or not name_nodes:
            continue
        definition_node = captures[definition_capture][0]
        name_node = name_nodes[0]
        symbol_name = _decode_node_text(source_bytes, name_node.start_byte, name_node.end_byte)
        kind = _capture_kind_to_symbol_kind(
            definition_capture,
            symbol_name,
            uppercase_constants=uppercase_constants,
        )
        # A file-scoped declaration (C# `namespace X;`) syntactically ends at its
        # semicolon but scopes everything after it, so widen it to its parent. Without
        # this, nothing nests inside it and qualified names lose their namespace.
        end_node = end[0] if (end := captures.get("range.end")) else definition_node
        if definition_node.type in file_scoped_types and definition_node.parent is not None:
            end_node = definition_node.parent
        start_node = definition_node
        if kind == SymbolKind.CLASS:
            wrapper = definition_node.parent
            if wrapper is not None and wrapper.type == "export_statement":
                # A decorator before "export" belongs to the wrapper in the TS grammar.
                decorator = wrapper.child_by_field_name("decorator")
                if decorator is not None and decorator.end_byte <= definition_node.start_byte:
                    start_node = decorator
        signature_start = definition_node.start_byte
        if prefix_field and (prefix := definition_node.child_by_field_name(prefix_field)):
            header = prefix.next_sibling
            while header is not None and header.is_extra:
                header = header.next_sibling
            if header is not None:
                signature_start = header.start_byte
        signature = _signature_for_range(source_bytes, signature_start, definition_node.end_byte)
        if (
            (parameters := captures.get("signature.parameters"))
            and signature
            and signature.startswith("[")
            and not source_bytes[name_node.end_byte : parameters[0].start_byte].strip()
        ):
            # Keep attribute offsets for navigation but expose the declaration to resolution.
            line_start = source_bytes.rfind(b"\n", signature_start, name_node.start_byte) + 1
            if (
                line_start > signature_start
                and parameters[0].end_byte - line_start <= 512
                and b"static" in source_bytes[line_start : name_node.start_byte].split()
            ):
                signature = _signature_for_range(source_bytes, line_start, definition_node.end_byte)
        if body := captures.get("signature.body"):
            # Attributes and conditional modifiers can occupy their own lines.
            # Keep the header through the opening brace, including primary parameters.
            line_start = source_bytes.rfind(b"\n", signature_start, name_node.start_byte) + 1
            header_start = max(signature_start, line_start)
            header_end = body[0].start_byte + 1
            if header_end - header_start <= 512:
                signature = " ".join(
                    _decode_node_text(source_bytes, header_start, header_end).split()
                )
        if (
            signature
            and (
                (
                    kind == SymbolKind.METHOD
                    and re.search(r"\(\s*this\s|\bstatic\b|^private void ", signature)
                )
                or (
                    kind == SymbolKind.FIELD
                    and re.fullmatch(r"private readonly \w+ \w+;", signature)
                )
                or (
                    kind == SymbolKind.PROPERTY
                    and re.match(r"public \w+ \w+ (?:=>|\{ get; \})", signature)
                )
            )
            and (syntax := get_reference_syntax(language))
            and syntax.conditional_types
            and _conditional(source_bytes, definition_node, syntax)
        ):
            # Conditional declarations cannot prove an extension or its receiver.
            signature = None
        extracted.append(
            _ExtractedSymbol(
                language=language,
                kind=kind,
                native_kind=definition_node.type,
                name=symbol_name,
                owner=_declaration_owner(captures, source_bytes),
                file_path=stored_file_path,
                declaration_line=definition_node.start_point[0] + 1,
                start_line=start_node.start_point[0] + 1,
                end_line=end_node.end_point[0] + 1,
                start_byte=start_node.start_byte,
                end_byte=end_node.end_byte,
                signature=signature,
            )
        )

    extracted.sort(
        key=lambda item: (item.start_byte, -(item.end_byte - item.start_byte), item.name)
    )
    _assign_containers(extracted)
    for index, _ in enumerate(extracted):
        _qualified_name(extracted, index, separator)

    symbols: list[Symbol] = []
    occurrences: dict[str, int] = {}
    for item in extracted:
        base_id = _symbol_id(item)
        occurrence = occurrences.get(base_id, 0) + 1
        occurrences[base_id] = occurrence
        symbol_id = base_id if occurrence == 1 else f"{base_id}@{occurrence}"
        symbols.append(
            Symbol(
                id=symbol_id,
                language=item.language,
                kind=item.kind,
                native_kind=item.native_kind,
                name=item.name,
                qualified_name=item.qualified_name,
                file_path=item.file_path,
                container_id=symbols[item.container_index].id
                if item.container_index is not None
                else None,
                start_line=item.start_line,
                end_line=item.end_line,
                start_byte=item.start_byte,
                end_byte=item.end_byte,
                signature=item.signature,
                source="tree-sitter",
                confidence=Confidence.HIGH,
            )
        )
    return symbols


# When several patterns match one identifier, the most specific usage kind wins. One
# source location stays exactly one usage; only its label is decided here. `invocation`
# outranks `member-access` because a receiver call matches both patterns and only the
# invocation label proves control transfers into the target.
_USAGE_KIND_PRIORITY: tuple[str, ...] = (
    "nameof",
    "object-creation",
    "base-type",
    "decorator",
    "attribute",
    "type-literal",
    "cast-and-pattern",
    "return-type",
    "declared-type",
    "type-argument",
    "invocation",
    "generic-type",
    "member-access",
)


@lru_cache(maxsize=128)
def _usage_kind_for_capture(capture_name: str) -> str | None:
    """Map a `reference.<suffix>` capture to a usage-kind id, or None if unlabelled.

    A bare `@reference` capture carries no positional information, so languages that
    advertise no usage kinds report none rather than a placeholder.
    """
    _, _, suffix = capture_name.partition(".")
    return suffix.replace("_", "-") if suffix else None


def _usage_kind_rank(usage_kind: str | None) -> int:
    if usage_kind is None:
        return len(_USAGE_KIND_PRIORITY)
    try:
        return _USAGE_KIND_PRIORITY.index(usage_kind)
    except ValueError:
        return len(_USAGE_KIND_PRIORITY)


def _field_child(node: Node, field: str) -> Node | None:
    return node.child_by_field_name(field)


def _is_same_node(left: Node | None, right: Node | None) -> bool:
    """Compare two nodes by identity of the underlying tree position.

    tree-sitter returns a fresh wrapper object per lookup, so `is` never matches.
    """
    if left is None or right is None:
        return False
    return left.id == right.id


def _node_text(source_bytes: bytes, node: Node) -> str:
    return _decode_node_text(source_bytes, node.start_byte, node.end_byte)


def _dotted_name(source_bytes: bytes, node: Node, syntax: ReferenceSyntax) -> str:
    """Return a node's dotted text with any alias qualifier reduced to its name side."""
    if node.type in syntax.alias_qualified_types:
        name_node = _field_child(node, syntax.name_field)
        return _node_text(source_bytes, name_node) if name_node is not None else ""
    if node.type in syntax.qualified_types:
        qualifier = _field_child(node, syntax.qualifier_field)
        name_node = _field_child(node, syntax.name_field)
        if qualifier is None or name_node is None:
            return _node_text(source_bytes, node)
        left = _dotted_name(source_bytes, qualifier, syntax)
        right = _node_text(source_bytes, name_node)
        return f"{left}.{right}" if left else right
    return _node_text(source_bytes, node)


_DOTTED_PATH = re.compile(r"[^\W\d]\w*(?:\.[^\W\d]\w*)*\Z", re.UNICODE)


def _qualified_text(source_bytes: bytes, node: Node, syntax: ReferenceSyntax) -> str | None:
    """Return the full dotted name a captured trailing identifier belongs to."""
    current = node
    parent = current.parent
    outermost: Node | None = None
    while parent is not None and parent.type in (
        *syntax.qualified_types,
        *syntax.alias_qualified_types,
    ):
        if not _is_same_node(_field_child(parent, syntax.name_field), current):
            break
        outermost = parent
        current = parent
        parent = current.parent
    if outermost is not None:
        return _dotted_name(source_bytes, outermost, syntax) or None

    # Expression positions spell dotted paths as nested member accesses rather than
    # qualified names. Only a pure `a.b.C` path counts; anything with a call, index,
    # or literal in the chain proves nothing about a declaration's qualified name.
    if parent is not None and parent.type in syntax.member_access_types:
        if not _is_same_node(_field_child(parent, _member_name_field(syntax)), node):
            return None
        chain = _node_text(source_bytes, parent)
        if _DOTTED_PATH.match(chain):
            return chain
    return None


def _member_name_field(syntax: ReferenceSyntax) -> str:
    return syntax.member_name_field or syntax.name_field


def _receiver_parts(
    source_bytes: bytes, node: Node, syntax: ReferenceSyntax
) -> tuple[str | None, str | None]:
    """Return (receiver text, receiver-call name) for a member access at this identifier.

    A plain receiver expression yields its source text. A call receiver
    (`factory(...).method()`) yields the called function's dotted name instead —
    arguments prove nothing and are never part of receiver evidence.
    """
    parent = node.parent
    if parent is None or parent.type not in syntax.member_access_types:
        return None, None
    if not _is_same_node(_field_child(parent, _member_name_field(syntax)), node):
        return None, None
    receiver = _field_child(parent, syntax.receiver_field)
    if receiver is None:
        return None, None
    if receiver.type in syntax.call_types:
        function_node = _field_child(receiver, syntax.call_function_field)
        if function_node is None:
            return None, None
        function_text = _node_text(source_bytes, function_node)
        if _DOTTED_PATH.match(function_text):
            return None, function_text
        return None, None
    return _node_text(source_bytes, receiver), None


def _base_type_name(source_bytes: bytes, node: Node, syntax: ReferenceSyntax) -> str | None:
    """Reduce a type expression to the simple name of the declaration it names."""
    if node.type == syntax.scalar_type:
        if node.parent and node.parent.type in syntax.type_wrapper_types:
            return None
        name = _node_text(source_bytes, node)
        if name in syntax.scalar_names and not _conditional(source_bytes, node, syntax):
            return name
        return None
    if node.type in syntax.opaque_type_types:
        return None
    if node.type in syntax.type_wrapper_types:
        inner = _field_child(node, syntax.type_field)
        if inner is None:
            # Python's `type` wrapper holds its annotation as an unnamed child.
            inner = next(iter(node.named_children), None)
        return _base_type_name(source_bytes, inner, syntax) if inner is not None else None
    if node.type in syntax.generic_types:
        for child in node.children:
            if child.type == "identifier":
                return _node_text(source_bytes, child)
        return None
    if node.type in syntax.dotted_type_types:
        text = _node_text(source_bytes, node)
        if _DOTTED_PATH.match(text):
            return text.split(".")[-1]
        return None
    if node.type in syntax.qualified_types or node.type in syntax.alias_qualified_types:
        return _dotted_name(source_bytes, node, syntax)
    if node.type == "identifier":
        return _node_text(source_bytes, node)
    return None


def _conditional(source: bytes, node: Node, syntax: ReferenceSyntax) -> bool:
    current = node.parent
    while current is not None:
        # Recovery can nest a whole type under a conditional modifier.
        if current.type in syntax.conditional_types and not (
            current.has_error
            and re.match(
                rb"#if[^\n]*\s+(?:public|internal)\s+#else\s+(?:public|internal)\s+#endif\s+",
                source[current.start_byte : min(current.start_byte + 256, node.start_byte)],
            )
        ):
            return True
        current = current.parent
    return False


def _sequence_element(
    source: bytes, node: Node | None, syntax: ReferenceSyntax
) -> tuple[str, int] | None:
    if (
        not syntax.sequence_types
        or not node
        or node.type not in syntax.generic_types
        or node.has_error
    ):
        return None
    if (
        _base_type_name(source, node, syntax) not in syntax.sequence_types
        or _type_arity(node, syntax) != 1
    ):
        return None
    element = node.named_children[-1].named_children[0]
    if element.type not in ("identifier", *syntax.generic_types) or _conditional(
        source, node, syntax
    ):
        return None
    name = _base_type_name(source, element, syntax)
    return (name, _type_arity(element, syntax)) if name else None


def _type_arity(node: Node | None, syntax: ReferenceSyntax) -> int:
    if node is None or node.type not in syntax.generic_types or not node.named_child_count:
        return 0
    arguments = node.named_children[-1]
    return sum(not child.is_extra for child in arguments.named_children)


def _direct_base(source: bytes, node: Node, syntax: ReferenceSyntax) -> str | None:
    owner = node.parent
    while owner is not None:
        if owner.type in syntax.method_owners:
            bases = next((c for c in owner.named_children if c.type == syntax.base_list_type), None)
            if bases is None or not bases.named_children:
                return None
            return _base_type_name(source, bases.named_children[0], syntax)
        owner = owner.parent
    return None


def _receiver_type(source: bytes, receiver: Node, syntax: ReferenceSyntax) -> str | None:
    """Read an explicit cast, construction or direct base without evaluating expressions."""
    if receiver.type == syntax.base_receiver:
        return _direct_base(source, receiver, syntax)
    while receiver.type in syntax.expression_wrappers and len(receiver.named_children) == 1:
        receiver = receiver.named_children[0]
    if receiver.type in syntax.typed_expressions:
        declared = _field_child(receiver, syntax.type_field)
        if declared is not None:
            return _base_type_name(source, declared, syntax)
    return None


def _constructor_call_type(source_bytes: bytes, node: Node, syntax: ReferenceSyntax) -> str | None:
    """Return the called name when a binder's value is a direct call (`x = Foo(...)`).

    This records the call target as a *candidate* type name only; the resolver's
    unique-type-kind gate decides whether it actually names a type, so binding to a
    factory function or an unknown name proves nothing and stays ambiguous.
    """
    for value_field in syntax.binder_value_fields:
        value = _field_child(node, value_field)
        if value is None or value.type not in syntax.call_types:
            continue
        function_node = _field_child(value, syntax.call_function_field)
        if function_node is None:
            continue
        function_text = _node_text(source_bytes, function_node)
        if _DOTTED_PATH.match(function_text):
            return function_text.split(".")[-1]
    return None


def _binder_scope(node: Node, syntax: ReferenceSyntax) -> tuple[int, int] | None:
    """Return the byte range of the nearest scope-defining ancestor of a binder."""
    current = node.parent
    while current is not None:
        if current.type in syntax.scope_types:
            return current.start_byte, current.end_byte
        current = current.parent
    return None


def _binder_frame(node: Node, syntax: ReferenceSyntax, root: Node) -> tuple[int, int]:
    """Return the byte range of the nearest frame-defining ancestor of a binder.

    Languages without frame metadata treat the whole file as one frame, which keeps
    their current single-frame rebinding behavior.
    """
    if syntax.frame_types:
        current = node.parent
        while current is not None:
            if current.type in syntax.frame_types:
                return current.start_byte, current.end_byte
            current = current.parent
    return root.start_byte, root.end_byte


def _parameter_name(child: Node, source_bytes: bytes, syntax: ReferenceSyntax) -> str | None:
    """Return the bound name of one parameter-list child, typed or not."""
    if child.type in syntax.binder_name_child_types:
        return _node_text(source_bytes, child)
    for name_field in syntax.binder_name_fields:
        found = _field_child(child, name_field)
        if found is not None:
            return _node_text(source_bytes, found)
    for sub in child.named_children:
        if sub.type in syntax.binder_name_child_types:
            return _node_text(source_bytes, sub)
    return None


def _untyped_target_names(node: Node, source_bytes: bytes, syntax: ReferenceSyntax) -> list[str]:
    """All identifier names bound by an untyped binder target.

    Recursive: a tuple/pattern target binds every identifier inside it. Over-
    collection (`for x[0] in items` also yielding `x`) is safe — untyped bindings
    only ever block proofs, never create them.
    """
    if node.type in syntax.binder_name_child_types:
        return [_node_text(source_bytes, node)]
    names: list[str] = []
    for child in node.named_children:
        names.extend(_untyped_target_names(child, source_bytes, syntax))
    return names


def _callable_parameter_names(
    callable_node: Node, source_bytes: bytes, syntax: ReferenceSyntax
) -> list[str]:
    params = next(
        (
            child
            for child in callable_node.named_children
            if child.type in syntax.parameter_list_types
        ),
        None,
    )
    if params is None:
        return []
    names = [
        name
        for child in params.named_children
        if (name := _parameter_name(child, source_bytes, syntax)) is not None
    ]
    return names


def _decorator_base_name(text: str) -> str:
    """Reduce a decorator spelling to its base name (`@builtins.staticmethod()` -> that base)."""
    return text.lstrip("@").strip().split("(", 1)[0].rsplit(".", 1)[-1].strip()


def _is_static_callable(callable_node: Node, source_bytes: bytes, syntax: ReferenceSyntax) -> bool:
    # Matching by base name treats any `@unrelated.staticmethod` attribute as static
    # too — deliberately conservative: it can only withdraw a self-proof, never
    # fabricate one.
    parent = callable_node.parent
    if parent is None or parent.type not in syntax.decorator_wrapper_types:
        return False
    return any(
        child.type in syntax.decorator_types
        and _decorator_base_name(_node_text(source_bytes, child)) in syntax.static_decorators
        for child in parent.named_children
    )


def _structural_self(
    node: Node, receiver_text: str, source_bytes: bytes, syntax: ReferenceSyntax
) -> bool:
    """Return whether a `self`/`cls`-spelled receiver is structurally the instance.

    Walking enclosing callables innermost-outward, the first one that declares the
    spelling among its parameters decides: the spelling must be its FIRST parameter
    and the callable must not carry a static decorator. A spelling no enclosing
    callable declares is just a name and proves nothing.
    """
    current = node.parent
    while current is not None:
        if current.type in syntax.callable_types:
            parameters = _callable_parameter_names(current, source_bytes, syntax)
            if receiver_text in parameters:
                return parameters[0] == receiver_text and not _is_static_callable(
                    current, source_bytes, syntax
                )
        current = current.parent
    return False


def _build_file_scope(
    syntax: ReferenceSyntax | None,
    source_bytes: bytes,
    tree: Tree,
    nodes: Sequence[Node],
    symbols: Sequence[Symbol],
    module: ModuleBindings | None,
    package: PackageFile | None,
    rust: RustModule | None,
) -> FileScope:
    """Collect namespaces, imports, and declared-type bindings from one syntax tree."""
    if syntax is None:
        return FileScope(module=module, package=package, rust=rust)

    namespaces: list[tuple[str, int, int]] = []
    imported: list[str] = []
    using_scopes: list[tuple[str | None, int, int]] = []
    aliases: list[tuple[str, str]] = []
    bindings: list[TypeBinding] = []
    return_types: dict[str, str] = {}
    conflicting_returns: set[str] = set()
    local_functions = (
        {s.start_byte: s for s in symbols if s.native_kind == syntax.local_function_type}
        if syntax.local_function_type
        else {}
    )

    for node in nodes:
        if node.type in syntax.namespace_types:
            name_node = _field_child(node, syntax.name_field)
            if name_node is not None:
                namespaces.append(
                    (
                        _dotted_name(source_bytes, name_node, syntax),
                        node.start_byte,
                        node.end_byte,
                    )
                )
            continue
        if node.type in syntax.import_types:
            alias_node = _field_child(node, syntax.name_field)
            target = next(
                (
                    child
                    for child in reversed(node.children)
                    if child.type
                    in ("identifier", *syntax.qualified_types, *syntax.alias_qualified_types)
                    and not _is_same_node(child, alias_node)
                ),
                None,
            )
            if target is None:
                continue
            target_text = _dotted_name(source_bytes, target, syntax)
            if alias_node is not None:
                aliases.append((_node_text(source_bytes, alias_node), target_text))
            else:
                imported.append(target_text)
                parent = node.parent
                if parent and syntax.conditional_types:
                    if _conditional(source_bytes, node, syntax) or any(
                        c.type == "static" for c in node.children
                    ):
                        using_scopes.append((None, 0, tree.root_node.end_byte))
                    else:
                        using_scopes.append((target_text, parent.start_byte, parent.end_byte))
            continue
        if node.type in syntax.alias_import_types:
            # An import alias rebinds a local name; only `alias_field` names the
            # binding (the node's `name` field is the imported path). The alias is a
            # shadow only — references are never resolved through it.
            alias_target = _field_child(node, syntax.alias_field)
            scope = _binder_scope(node, syntax)
            if alias_target is not None and scope is not None:
                frame = _binder_frame(node, syntax, tree.root_node)
                bindings.append(
                    TypeBinding(
                        name=_node_text(source_bytes, alias_target),
                        type_name=None,
                        scope_start_byte=scope[0],
                        scope_end_byte=scope[1],
                        frame_start_byte=frame[0],
                        frame_end_byte=frame[1],
                    )
                )
            continue
        if node.type in syntax.untyped_binder_types:
            # Loop/`as`/comprehension/walrus targets bind names with no type
            # evidence; never infer a type here (a loop variable is not typed by
            # its iterable's call).
            target = next(
                (
                    found
                    for field in syntax.binder_name_fields
                    if (found := _field_child(node, field)) is not None
                ),
                node,
            )
            scope = _binder_scope(node, syntax)
            if scope is not None:
                frame = _binder_frame(node, syntax, tree.root_node)
                for target_name in _untyped_target_names(target, source_bytes, syntax):
                    bindings.append(
                        TypeBinding(
                            name=target_name,
                            # Conditional declarations stay shadows without a target.
                            local_function=local_functions.get(node.start_byte)
                            if node.parent and node.parent.type in syntax.scope_types
                            else None,
                            type_name=None,
                            scope_start_byte=scope[0],
                            scope_end_byte=scope[1],
                            frame_start_byte=frame[0],
                            frame_end_byte=frame[1],
                        )
                    )
            continue
        if node.type in syntax.callable_types:
            name_node = _field_child(node, syntax.name_field)
            annotation = _field_child(node, syntax.return_type_field)
            if name_node is not None and annotation is not None:
                return_type = _base_type_name(source_bytes, annotation, syntax)
                if return_type is not None:
                    callable_name = _node_text(source_bytes, name_node)
                    if callable_name in return_types and return_types[callable_name] != (
                        return_type
                    ):
                        conflicting_returns.add(callable_name)
                    else:
                        return_types[callable_name] = return_type
            if syntax.callable_defs_bind_names and name_node is not None:
                scope = _binder_scope(node, syntax)
                if scope is not None:
                    frame = _binder_frame(node, syntax, tree.root_node)
                    bindings.append(
                        TypeBinding(
                            name=_node_text(source_bytes, name_node),
                            type_name=None,
                            scope_start_byte=scope[0],
                            scope_end_byte=scope[1],
                            frame_start_byte=frame[0],
                            frame_end_byte=frame[1],
                        )
                    )
        if node.type in syntax.parameter_list_types:
            enclosing = node.parent
            if enclosing is not None:
                for child in node.named_children:
                    # Typed parameters are binders and already yield typed bindings.
                    if child.type in syntax.binder_types:
                        continue
                    parameter_name = _parameter_name(child, source_bytes, syntax)
                    if parameter_name is None:
                        continue
                    bindings.append(
                        TypeBinding(
                            name=parameter_name,
                            type_name=None,
                            scope_start_byte=enclosing.start_byte,
                            scope_end_byte=enclosing.end_byte,
                            frame_start_byte=enclosing.start_byte,
                            frame_end_byte=enclosing.end_byte,
                            parameter=True,
                        )
                    )
            continue
        if node.type in syntax.binder_types:
            type_node = _field_child(node, syntax.type_field)
            name_node = next(
                (
                    found
                    for field in syntax.binder_name_fields
                    if (found := _field_child(node, field)) is not None
                ),
                None,
            )
            if name_node is None and syntax.binder_name_child_types:
                name_node = next(
                    (
                        child
                        for child in node.named_children
                        if child.type in syntax.binder_name_child_types
                    ),
                    None,
                )
            if name_node is None:
                continue
            type_name = (
                _base_type_name(source_bytes, type_node, syntax)
                if type_node is not None
                else _constructor_call_type(source_bytes, node, syntax)
            )
            scope = _binder_scope(node, syntax)
            if scope is None:
                continue
            frame = _binder_frame(node, syntax, tree.root_node)
            iterable = None
            if node.type == syntax.iteration_type:
                body = _field_child(node, "body")
                items = _field_child(node, "right")
                if body:
                    scope = (body.start_byte, body.end_byte)
                    if (
                        type_node
                        and type_node.type in syntax.implicit_types
                        and items
                        and items.type == "identifier"
                        and name_node.type == "identifier"
                        and not _conditional(source_bytes, node, syntax)
                        and not any(child.type == "await" for child in node.children)
                    ):
                        iterable = _node_text(source_bytes, items)
            # An untyped binding (`x = value`) proves no type but still shadows the
            # name, so it is recorded and gates type-name receiver proofs.
            bindings.append(
                TypeBinding(
                    name=_node_text(source_bytes, name_node),
                    type_name=type_name,
                    scope_start_byte=scope[0],
                    scope_end_byte=scope[1],
                    type_arity=_type_arity(type_node, syntax),
                    annotated=type_node is not None and type_name is not None,
                    element=_sequence_element(source_bytes, type_node, syntax),
                    iterable=iterable,
                    frame_start_byte=frame[0],
                    frame_end_byte=frame[1],
                )
            )
            continue
        if node.type in syntax.declarator_parent_types:
            type_node = _field_child(node, syntax.type_field)
            type_name = (
                _base_type_name(source_bytes, type_node, syntax) if type_node is not None else None
            )
            for child in node.children:
                if child.type != syntax.declarator_type:
                    continue
                name_node = _field_child(child, syntax.name_field)
                scope = _binder_scope(node, syntax)
                if name_node is None or scope is None:
                    continue
                frame = _binder_frame(node, syntax, tree.root_node)
                declared = type_name
                initializer = None
                if type_node is not None and type_node.type in syntax.implicit_types:
                    value = child.named_children[-1]
                    declared = _receiver_type(source_bytes, value, syntax)
                    if (
                        value.type in syntax.member_access_types
                        and not child.has_error
                        and (pair := re.fullmatch(r"(\w+)\.(\w+)", _node_text(source_bytes, value)))
                        # Patterns and deconstruction can introduce untracked shadows.
                        # Require the first mention in a bounded method prefix.
                        and value.start_byte - frame[0] <= 1024
                        and pair[1].encode() not in source_bytes[frame[0] : value.start_byte]
                        and b"\\" not in source_bytes[frame[0] : value.start_byte]
                        and not _conditional(source_bytes, node, syntax)
                    ):
                        initializer = pair[1], pair[2], value.start_byte
                bindings.append(
                    TypeBinding(
                        name=_node_text(source_bytes, name_node),
                        type_name=declared,
                        member_initializer=initializer,
                        scope_start_byte=scope[0],
                        scope_end_byte=scope[1],
                        type_arity=_type_arity(type_node, syntax),
                        annotated=declared is not None,
                        element=_sequence_element(source_bytes, type_node, syntax),
                        frame_start_byte=frame[0],
                        frame_end_byte=frame[1],
                    )
                )

    return FileScope(
        namespaces=tuple(namespaces),
        imported_namespaces=tuple(dict.fromkeys(imported)),
        using_scopes=tuple(using_scopes),
        aliases=tuple(dict.fromkeys(aliases)),
        bindings=tuple(bindings),
        return_types=tuple(
            (name, type_name)
            for name, type_name in return_types.items()
            if name not in conflicting_returns
        ),
        self_receivers=syntax.self_receivers,
        identifier_escape=syntax.identifier_escape,
        module=module,
    )


def _extract_references(
    language: str,
    source_bytes: bytes,
    matches: _Matches,
    tree: Tree,
    symbols: Sequence[Symbol],
    file_path: str,
    package: PackageFile | None = None,
) -> list[RawReference]:
    syntax = get_reference_syntax(language)

    # One usage per source span; the highest-priority matching capture names its kind.
    anchors: dict[tuple[int, int], tuple[Node, str | None, str | None]] = {}
    method_calls: dict[int, dict[str, list[Node]]] = {}
    has_local_calls = False
    has_ordered_calls = False
    for _, captures in matches:
        dispatch = None
        if len(captures) > 1:
            for key in captures:
                if key.startswith("dispatch."):
                    dispatch = key
                    break
        if dispatch == "dispatch.local_function":
            has_local_calls = True
        elif dispatch == "dispatch.ordered_function":
            has_ordered_calls = True
        for capture_name, nodes in captures.items():
            if capture_name != "reference" and not capture_name.startswith("reference."):
                continue
            usage_kind = _usage_kind_for_capture(capture_name)
            for node in nodes:
                span = (node.start_byte, node.end_byte)
                existing = anchors.get(span)
                if existing is not None and _usage_kind_rank(existing[1]) <= _usage_kind_rank(
                    usage_kind
                ):
                    continue
                anchors[span] = (node, usage_kind, dispatch)
                if dispatch in ("dispatch.method", "dispatch.constructor"):
                    method_calls[node.start_byte] = captures

    local_targets: dict[int, str] = {}
    if has_ordered_calls:
        local_targets = ordered_function_targets(
            symbols, matches, LANGUAGES[language].indirect_call_ancestors
        )
    elif has_local_calls and not tree.root_node.has_error:
        local_targets = local_function_targets(
            symbols,
            matches,
            get_file_scoped_container_types(language),
            package.calls if package and not package.conditional else None,
        )
    partial_classes = (
        {
            symbol.id
            for symbol in symbols
            if symbol.kind is SymbolKind.CLASS and "partial class " in (symbol.signature or "")
        }
        if method_calls
        else set()
    )
    raw_refs: list[RawReference] = []
    spans = sorted(anchors)
    for span, from_symbol in zip(spans, _enclosing_symbols(symbols, spans), strict=True):
        node, usage_kind, dispatch = anchors[span]
        local_target = None
        if dispatch in ("dispatch.local_function", "dispatch.ordered_function"):
            local_target = local_targets.get(node.start_byte)
            if (
                local_target is None
                or from_symbol is None
                or from_symbol.kind not in (SymbolKind.METHOD, SymbolKind.FUNCTION)
            ):
                local_target = None
                usage_kind = None
                dispatch = "dispatch.external"
        # Usages outside any indexed declaration (C# top-level statements) are still
        # real usages; they are anchored to the file rather than dropped.
        # Default arguments run in the defining scope, outside the method body.
        lexical_lookup = dispatch == "dispatch.lexical_only"
        if (
            dispatch == "dispatch.lexical"
            and from_symbol is not None
            and from_symbol.kind is SymbolKind.METHOD
        ):
            method = tree.root_node.descendant_for_byte_range(
                from_symbol.start_byte, from_symbol.end_byte
            )
            body = method.child_by_field_name("body") if method is not None else None
            lexical_lookup = body is not None and body.start_byte <= node.start_byte
        receiver_text: str | None = None
        receiver_call: str | None = None
        receiver_is_self = False
        method_call: MethodCall | None = None
        if syntax is not None and dispatch == "dispatch.method":
            captures = method_calls[node.start_byte]
            receiver = captures["receiver"][0] if "receiver" in captures else None
            if receiver is not None:
                receiver_text = _node_text(source_bytes, receiver)
                receiver_is_self = receiver.type in syntax.self_receivers
            arguments = [c for c in captures[dispatch][0].named_children if not c.is_extra]
            owner_base = (
                _direct_base(source_bytes, node, syntax)
                if arguments and (receiver is None or receiver_is_self)
                else None
            )
            static = from_symbol is not None and "static" in (from_symbol.signature or "").split()
            instance = (
                receiver is None
                and from_symbol is not None
                and from_symbol.kind == SymbolKind.METHOD
                and from_symbol.container_id in partial_classes
                and bool(from_symbol.signature)
                and not static
            )
            method_call = MethodCall(
                instance=instance,
                argument_kinds=tuple(
                    arg.named_children[0].type if arg.named_child_count == 1 else ""
                    for arg in arguments
                )
                if instance and len(arguments) in (2, 3)
                else (),
                language=language,
                arguments=len(arguments),
                # Never use a nested callback as evidence for its enclosing caller.
                direct_positional=from_symbol is not None
                and (
                    instance
                    or (receiver is None and static)
                    or (receiver is not None and len(arguments) == 2)
                )
                and not captures[dispatch][0].has_error
                and all(arg.child_count == 1 for arg in arguments)
                and _binder_frame(node, syntax, tree.root_node)
                == (from_symbol.start_byte, from_symbol.end_byte),
                owner_base=owner_base,
                argument_names=tuple(
                    _node_text(source_bytes, arg)
                    if arg.named_child_count == 1
                    and arg.named_children[0].type in ("identifier", *syntax.member_access_types)
                    else ""
                    for arg in arguments
                )
                if owner_base
                or (receiver and len(arguments) in (1, 2))
                or (instance and len(arguments) in (2, 3))
                else (),
                type_arguments=sum(
                    not child.is_extra for child in captures["type_args"][0].named_children
                )
                if "type_args" in captures
                else 0,
                receiver_type=_receiver_type(source_bytes, receiver, syntax) if receiver else None,
                base=receiver is not None and receiver.type == syntax.base_receiver,
            )
        elif syntax is not None:
            receiver_text, receiver_call = _receiver_parts(source_bytes, node, syntax)
            if receiver_text is not None and receiver_text in syntax.self_receivers:
                receiver_is_self = _structural_self(node, receiver_text, source_bytes, syntax)
        row, column = node.start_point
        raw_refs.append(
            RawReference(
                name=_decode_node_text(source_bytes, node.start_byte, node.end_byte),
                start_line=row + 1,
                start_byte_col=column + 1,
                start_byte=span[0],
                file_path=from_symbol.file_path if from_symbol is not None else file_path,
                language=language,
                from_symbol=from_symbol,
                usage_kind=usage_kind,
                qualified_text=(
                    _qualified_text(source_bytes, node, syntax) if syntax is not None else None
                ),
                receiver_text=receiver_text,
                receiver_call=receiver_call,
                receiver_is_self=receiver_is_self,
                external_member_call=dispatch == "dispatch.external",
                self_member_call=dispatch == "dispatch.self",
                lexical_lookup=lexical_lookup,
                method_call=method_call,
                local_target_id=local_target,
                constructor_arguments=sum(
                    not c.is_extra
                    for c in method_calls[node.start_byte][dispatch][0].named_children
                )
                if dispatch == "dispatch.constructor"
                else None,
            )
        )
    return raw_refs


def parse_source(
    path: Path,
    language: str,
    source_bytes: bytes,
    workspace_root: Path | None = None,
) -> ParsedSource:
    """Extract declarations and references from a shared source snapshot."""
    tree_sitter_language = get_installed_language(to_treesitter_name(language))
    tree = Parser(tree_sitter_language).parse(source_bytes)
    syntax = get_reference_syntax(language)
    module_query = module_query_text(language, tree, path)
    query, split, scope_start, module_start = _combined_query(
        tree_sitter_language,
        load_query(language, "symbols"),
        _reference_query(language),
        syntax,
        module_query,
    )
    definitions: _Matches = []
    usages: _Matches = []
    scope_nodes: list[Node] = []
    module_captures: dict[str, list[Node]] = defaultdict(list)
    for match in QueryCursor(query).matches(tree.root_node, _symbol_query_predicate):
        if match[0] < split:
            definitions.append(match)
        elif match[0] < scope_start:
            usages.append(match)
        elif match[0] < module_start:
            scope_nodes.extend(match[1]["scope"])
        else:
            for key, nodes in match[1].items():
                module_captures[key].extend(nodes)
    symbols = _extract_symbols(path, language, source_bytes, definitions, workspace_root)
    package = package_file(language, path, source_bytes, tree, symbols, usages)
    references = _extract_references(
        language,
        source_bytes,
        usages,
        tree,
        symbols,
        _stored_file_path(path, workspace_root),
        package,
    )
    return ParsedSource(
        symbols=symbols,
        references=references,
        scope=_build_file_scope(
            syntax,
            source_bytes,
            tree,
            scope_nodes,
            symbols,
            package=package,
            rust=rust_module(language, tree, symbols, usages),
            module=_collect_bindings(module_captures, source_bytes, symbols)
            if module_query
            else None,
        ),
    )


def parse_file(path: Path, language: str, workspace_root: Path | None = None) -> list[Symbol]:
    """Parse a source file into normalized symbols."""
    tree_sitter_language = get_installed_language(to_treesitter_name(language))
    source_bytes = path.read_bytes()
    tree = Parser(tree_sitter_language).parse(source_bytes)
    query = _compiled_query(tree_sitter_language, load_query(language, "symbols"))
    matches = QueryCursor(query).matches(tree.root_node, _symbol_query_predicate)
    return _extract_symbols(path, language, source_bytes, matches, workspace_root)


def extract_references(
    path: Path,
    language: str,
    symbols: Sequence[Symbol],
    workspace_root: Path | None = None,
) -> list[RawReference]:
    """Extract raw symbol references from one source file."""
    tree_sitter_language = get_installed_language(to_treesitter_name(language))
    source_bytes = path.read_bytes()
    tree = Parser(tree_sitter_language).parse(source_bytes)
    query_text = _reference_query(language)
    if not query_text:
        return []
    query = _compiled_query(tree_sitter_language, query_text)
    return _extract_references(
        language,
        source_bytes,
        QueryCursor(query).matches(tree.root_node),
        tree,
        symbols,
        _stored_file_path(path, workspace_root),
    )


def _candidate_symbol_ids(
    name: str,
    name_to_symbol_ids: Mapping[str, list[str]],
    separator: str = ".",
) -> list[str]:
    candidates: set[str] = set(name_to_symbol_ids.get(name, []))
    suffix = f"{separator}{name}"
    for indexed_name, symbol_ids in name_to_symbol_ids.items():
        if indexed_name.endswith(suffix):
            candidates.update(symbol_ids)
    return sorted(candidates)


def _unique_name_resolution(
    raw_ref: RawReference,
    name_to_symbol_ids: Mapping[str, list[str]],
) -> ResolvedReference:
    """Resolve by unique workspace-wide name only (no structural facts available)."""
    candidates = _candidate_symbol_ids(
        raw_ref.name,
        name_to_symbol_ids,
        name_separator(raw_ref.language),
    )
    return resolve_name_only(candidates)


def build_reference_relations(
    raw_refs: Sequence[RawReference],
    name_to_symbol_ids: Mapping[str, list[str]],
    *,
    facts: ResolutionFacts | None = None,
    scope: FileScope | None = None,
    resolved_calls: Mapping[tuple[int, int, str], ResolvedReference] | None = None,
    lookup: Callable[[str], Symbol | None] | None = None,
) -> list[Relation]:
    """Resolve raw references into deterministic reference relations.

    Without `facts` this falls back to unique-name resolution, which is what callers
    holding only a name index (and every language lacking `ReferenceSyntax`) get.
    """
    relations: list[Relation] = []
    file_scope = scope if scope is not None else FileScope()
    call_overrides = resolved_calls or {}
    has_scope = bool(file_scope.namespaces or file_scope.imported_namespaces or file_scope.aliases)
    for raw_ref in raw_refs:
        skip_enclosing = raw_ref.external_member_call or raw_ref.lexical_lookup
        resolved = (
            call_overrides.get(
                (raw_ref.start_line, raw_ref.start_byte_col, raw_ref.qualified_text or raw_ref.name)
            )
            if raw_ref.usage_kind == "invocation"
            else None
        )
        if raw_ref.local_target_id is not None:
            resolved = ResolvedReference(
                raw_ref.local_target_id, Confidence.MEDIUM, ResolutionMethod.SCOPED
            )
        has_override = resolved is not None
        if resolved is None and facts is None:
            resolved = _unique_name_resolution(raw_ref, name_to_symbol_ids)
        elif resolved is None and facts is not None and raw_ref.method_call:
            receiver = raw_ref.receiver_text
            binding = (
                file_scope.declared_type_at(receiver, raw_ref.start_byte) if receiver else None
            )

            def argument_type(name: str, position: int = raw_ref.start_byte) -> str | None:
                declared = file_scope.declared_type_at(name, position)
                return declared.type_name if declared else None

            collection = (
                file_scope.declared_type_at(binding.iterable, binding.scope_start_byte - 1)
                if binding and binding.iterable
                else None
            )
            method_call = raw_ref.method_call
            sequence = (
                file_scope.declared_type_at(method_call.argument_names[0], raw_ref.start_byte)
                if receiver
                and method_call.direct_positional
                and len(method_call.argument_names) == 2
                else None
            )
            resolved = resolve_method_call(
                argument_sequence=(sequence.type_name, sequence.element[0])
                if sequence and sequence.type_name and sequence.element and not sequence.element[1]
                else None,
                imports=file_scope.imports_at(raw_ref.start_byte),
                collection=(collection.type_name, *collection.element)
                if collection and collection.type_name and collection.element
                else None,
                argument_type=argument_type,
                argument_root_bound=bool(
                    raw_ref.method_call.argument_names
                    and file_scope.binds_name_at(
                        raw_ref.method_call.argument_names[0].partition(".")[0], raw_ref.start_byte
                    )
                ),
                indexed_property=file_scope.indexed_property(
                    receiver, raw_ref.start_byte, raw_ref.from_symbol
                )
                if receiver and "[" in receiver and not raw_ref.method_call.arguments
                else None,
                receiver_arity=binding.type_arity if binding else 0,
                local_function=file_scope.local_function_at(raw_ref.name, raw_ref.start_byte)
                if receiver is None
                else None,
                name=raw_ref.name,
                receiver=receiver,
                call=raw_ref.method_call,
                lookup=lookup,
                receiver_type=raw_ref.method_call.receiver_type
                or (binding.type_name if binding else None),
                receiver_is_self=raw_ref.receiver_is_self,
                bound=file_scope.binds_name_at(
                    (receiver or raw_ref.name).partition(".")[0], raw_ref.start_byte
                ),
                enclosing=raw_ref.from_symbol.qualified_name if raw_ref.from_symbol else None,
                aliases=dict(file_scope.aliases),
                facts=facts,
            )
        elif (
            resolved is None
            and facts is not None
            and skip_enclosing
            and not has_scope
            and not raw_ref.qualified_text
            and not raw_ref.receiver_text
            and not raw_ref.receiver_call
        ):
            resolved = resolve_name_only(facts.targets_for(raw_ref.name))
        elif resolved is None and facts is not None:
            separator = name_separator(raw_ref.language)
            declared_type_of: dict[str, tuple[str, bool]] = {}
            receiver_bound_locally = False
            receiver_rebound = False
            if raw_ref.receiver_text:
                binding = file_scope.declared_type_at(
                    raw_ref.receiver_text,
                    raw_ref.start_byte,
                )
                if binding is not None and binding.type_name is not None:
                    # A constructor-derived type name that is itself locally bound
                    # (an alias, a local callable) names a value, not the type.
                    type_name_shadowed = not binding.annotated and file_scope.binds_name_at(
                        binding.type_name,
                        raw_ref.start_byte,
                    )
                    if not type_name_shadowed:
                        declared_type_of[raw_ref.receiver_text] = (
                            binding.type_name,
                            binding.annotated,
                        )
                # Local bindings shadow type names: the chain's root decides.
                receiver_bound_locally = file_scope.binds_name_at(
                    raw_ref.receiver_text.split(separator)[0],
                    raw_ref.start_byte,
                )
                receiver_rebound = file_scope.rebinds_name_at(
                    raw_ref.receiver_text,
                    raw_ref.start_byte,
                )
            return_type_of: dict[str, str] = {}
            receiver_call_bound_locally = False
            if raw_ref.receiver_call is not None:
                annotated_return = file_scope.return_type_of(raw_ref.receiver_call)
                if annotated_return is not None:
                    return_type_of[raw_ref.receiver_call] = annotated_return
                receiver_call_bound_locally = file_scope.binds_name_at(
                    raw_ref.receiver_call.split(separator)[0],
                    raw_ref.start_byte,
                )
            resolved = resolve_reference(
                name=raw_ref.name,
                qualified_text=raw_ref.qualified_text,
                receiver_text=raw_ref.receiver_text,
                receiver_call=raw_ref.receiver_call,
                start_byte=raw_ref.start_byte,
                enclosing_qualified_name=(
                    raw_ref.from_symbol.qualified_name
                    if raw_ref.from_symbol and not skip_enclosing
                    else None
                ),
                facts=facts,
                namespace=file_scope.namespace_at(raw_ref.start_byte),
                imported_namespaces=file_scope.imported_namespaces,
                aliases=dict(file_scope.aliases),
                declared_type_of=declared_type_of,
                return_type_of=return_type_of,
                self_receivers=file_scope.self_receivers,
                receiver_is_self=raw_ref.receiver_is_self,
                receiver_rebound=receiver_rebound,
                receiver_bound_locally=receiver_bound_locally,
                receiver_call_bound_locally=receiver_call_bound_locally,
            )
        assert resolved is not None
        if raw_ref.constructor_arguments is not None and facts and lookup:
            resolved = resolve_constructor(resolved, raw_ref.constructor_arguments, facts, lookup)
        anchor = raw_ref.from_symbol.id if raw_ref.from_symbol is not None else raw_ref.file_path
        target_kind = (
            facts.kinds.get(resolved.to_symbol_id)
            if facts is not None and resolved.to_symbol_id is not None
            else None
        )
        # Lexical helpers and members can share a name inside the same method.
        if (
            (skip_enclosing and not has_override and resolved.to_symbol_id == anchor)
            or (
                raw_ref.external_member_call
                and raw_ref.usage_kind is None
                and resolved.resolution == ResolutionMethod.UNIQUE_NAME
                and raw_ref.from_symbol is not None
                and raw_ref.from_symbol.kind == SymbolKind.FUNCTION
                and target_kind == SymbolKind.METHOD
                and resolved.to_symbol_id == raw_ref.from_symbol.container_id
            )
            or (raw_ref.lexical_lookup and target_kind == SymbolKind.METHOD)
            or (raw_ref.self_member_call and target_kind == SymbolKind.FUNCTION)
            or (
                raw_ref.usage_kind == "object-creation"
                and target_kind in LANGUAGES[raw_ref.language].creation_non_target_kinds
            )
            or (
                raw_ref.external_member_call
                and raw_ref.usage_kind is None
                and resolved.resolution == ResolutionMethod.UNIQUE_NAME
                and target_kind in LANGUAGES[raw_ref.language].external_non_target_kinds
            )
        ):
            resolved = ResolvedReference(None, Confidence.LOW, ResolutionMethod.UNRESOLVED)
        target = resolved.to_symbol_id or raw_ref.name
        qualified_name = raw_ref.qualified_text
        if file_scope.module is not None and raw_ref.usage_kind == "invocation":
            call = file_scope.module.calls.get(raw_ref.start_byte)
            # Even a pending base import must be revisited if a method becomes eligible.
            if isinstance(call, ImportedCall) and call.base is not None:
                qualified_name = f"super.{raw_ref.name}"
        relations.append(
            Relation(
                id=(f"references:{anchor}:{target}:{raw_ref.start_line}:{raw_ref.start_byte}"),
                kind=RelationKind.REFERENCES,
                from_symbol_id=(
                    raw_ref.from_symbol.id if raw_ref.from_symbol is not None else None
                ),
                to_symbol_id=resolved.to_symbol_id,
                from_file_path=raw_ref.file_path,
                to_file_path=None,
                to_name=raw_ref.name,
                source="tree-sitter",
                confidence=resolved.confidence,
                start_line=raw_ref.start_line,
                start_byte_col=raw_ref.start_byte_col,
                resolution=resolved.resolution,
                usage_kind=raw_ref.usage_kind,
                to_qualified_name=qualified_name,
            )
        )
    return relations


def build_relations(symbols: Sequence[Symbol]) -> list[Relation]:
    """Derive deterministic structural relations from extracted symbols."""
    relations: list[Relation] = []
    for symbol in symbols:
        if symbol.container_id is not None:
            relations.append(
                Relation(
                    id=f"contains:{symbol.container_id}:{symbol.id}",
                    kind=RelationKind.CONTAINS,
                    from_symbol_id=symbol.container_id,
                    to_symbol_id=symbol.id,
                    from_file_path=symbol.file_path,
                    to_file_path=symbol.file_path,
                    to_name=symbol.name,
                    source="tree-sitter",
                    confidence=Confidence.HIGH,
                )
            )
        if symbol.kind is SymbolKind.IMPORT:
            relations.append(
                Relation(
                    id=f"imports:{symbol.id}",
                    kind=RelationKind.IMPORTS,
                    from_symbol_id=symbol.id,
                    to_symbol_id=None,
                    from_file_path=symbol.file_path,
                    to_file_path=None,
                    to_name=symbol.name,
                    source="tree-sitter",
                    confidence=Confidence.HIGH,
                )
            )
    return relations
