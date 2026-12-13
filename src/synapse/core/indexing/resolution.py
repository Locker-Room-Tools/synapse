"""Conservative structural resolution of references to indexed declarations.

The algorithm here is language-agnostic. Every syntax-specific fact it consults —
dotted qualifiers, member-access receivers, declared types, namespaces and imports —
arrives pre-extracted on `RawReference`/`FileScope`, driven by the language's
`ReferenceSyntax` metadata.

Two honesty rules shape the whole module:

* A reference is marked `EXACT` only when the syntax plus the indexed declarations
  prove exactly one target. There is no compiler here, so proof means "the source text
  names it and precisely one indexed declaration answers to that name".
* Everything weaker stays explicitly weaker. Scope narrowing (namespaces, imports,
  enclosing type) is reported as `SCOPED` at medium confidence, because a syntactic
  index cannot fully model extension methods, inheritance, or partial declarations.

Nothing is ever promoted because it is nearby, in the same file, or popular.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from synapse.core.languages import reference_syntax
from synapse.core.models import Confidence, ResolutionMethod, Symbol, SymbolKind

# Declarations that can own members addressable through a receiver.
_TYPE_KINDS: frozenset[str] = frozenset(
    {
        str(SymbolKind.CLASS),
        str(SymbolKind.INTERFACE),
        str(SymbolKind.STRUCT),
        str(SymbolKind.RECORD),
        str(SymbolKind.ENUM),
        str(SymbolKind.TYPE),
    }
)

# Structural boilerplate: never a resolution target for a usage.
_NON_TARGET_KINDS: frozenset[str] = frozenset({str(SymbolKind.NAMESPACE), str(SymbolKind.IMPORT)})


@dataclass(frozen=True, slots=True)
class ResolutionFacts:
    """Indexed declaration facts consulted while resolving references.

    `suffix_index` maps every dotted suffix of every qualified name to the declaring
    symbol ids, so both simple-name and dotted-suffix lookups are constant time
    instead of a workspace-wide scan per reference.
    """

    kinds: Mapping[str, str]
    qualified_names: Mapping[str, str]
    exact_qualified: Mapping[str, tuple[str, ...]]
    suffix_index: Mapping[str, tuple[str, ...]]
    separator: str
    load_candidates: Callable[[str], None] | None = None

    def targets_for(self, dotted_name: str) -> tuple[str, ...]:
        """Return candidate ids whose qualified name ends at this dotted name."""
        if self.load_candidates is not None:
            self.load_candidates(dotted_name)
        return self.suffix_index.get(dotted_name, ())

    def exact_targets_for(self, qualified_name: str) -> tuple[str, ...]:
        """Return candidate ids whose qualified name is exactly this name."""
        if self.load_candidates is not None:
            self.load_candidates(qualified_name)
        return self.exact_qualified.get(qualified_name, ())


@dataclass(frozen=True, slots=True)
class ResolvedReference:
    """The outcome of resolving one reference site."""

    to_symbol_id: str | None
    confidence: Confidence
    resolution: ResolutionMethod


# Negative outcomes carry no site or workspace data and are immutable.
_UNRESOLVED = ResolvedReference(None, Confidence.LOW, ResolutionMethod.UNRESOLVED)
_AMBIGUOUS = ResolvedReference(None, Confidence.LOW, ResolutionMethod.AMBIGUOUS)


def build_resolution_facts(
    *,
    kinds: Mapping[str, str],
    qualified_names: Mapping[str, str],
    separator: str = ".",
) -> ResolutionFacts:
    """Precompute the exact and dotted-suffix lookups the resolver needs."""
    exact: dict[str, list[str]] = {}
    suffixes: dict[str, list[str]] = {}
    for symbol_id, qualified_name in qualified_names.items():
        if kinds.get(symbol_id) in _NON_TARGET_KINDS:
            continue
        exact.setdefault(qualified_name, []).append(symbol_id)
        segments = qualified_name.split(separator)
        for start in range(len(segments)):
            suffix = separator.join(segments[start:])
            # Each ID occurs once in the mapping and its suffixes strictly shrink.
            suffixes.setdefault(suffix, []).append(symbol_id)
    return ResolutionFacts(
        kinds=kinds,
        qualified_names=qualified_names,
        exact_qualified={name: tuple(sorted(ids)) for name, ids in exact.items()},
        suffix_index={name: tuple(sorted(ids)) for name, ids in suffixes.items()},
        separator=separator,
    )


def _unique(candidates: Sequence[str]) -> str | None:
    return candidates[0] if len(candidates) == 1 else None


def _exact(symbol_id: str) -> ResolvedReference:
    return ResolvedReference(symbol_id, Confidence.HIGH, ResolutionMethod.EXACT)


def _scoped(symbol_id: str) -> ResolvedReference:
    return ResolvedReference(symbol_id, Confidence.MEDIUM, ResolutionMethod.SCOPED)


def _resolve_type_name(type_name: str, facts: ResolutionFacts) -> str | None:
    """Return the qualified name of the single type declaration called `type_name`.

    Lenient: non-type candidates are ignored. Only annotation positions may use this
    — the syntax there already proves the name means a type.
    """
    candidates = [
        symbol_id
        for symbol_id in facts.targets_for(type_name)
        if facts.kinds.get(symbol_id) in _TYPE_KINDS
    ]
    unique_id = _unique(candidates)
    return facts.qualified_names.get(unique_id) if unique_id is not None else None


def _resolve_type_name_strict(type_name: str, facts: ResolutionFacts) -> str | None:
    """Return the single type declaration for a name no other declaration contests.

    Strict: any same-name non-type declaration (a function, a constant) is a shadow
    conflict, not something to silently discard. Value positions — constructor calls
    and static type access — must use this, because there the syntax proves nothing
    about the name meaning a type.
    """
    candidates = list(facts.targets_for(type_name))
    if any(facts.kinds.get(symbol_id) not in _TYPE_KINDS for symbol_id in candidates):
        return None
    unique_id = _unique(candidates)
    return facts.qualified_names.get(unique_id) if unique_id is not None else None


def _resolve_member_on_type(
    type_qualified_name: str,
    member: str,
    facts: ResolutionFacts,
) -> str | None:
    """Return the single member of a known type with this name, if there is one."""
    return _unique(facts.exact_targets_for(f"{type_qualified_name}{facts.separator}{member}"))


def _enclosing_type_qualified_name(
    enclosing_qualified_name: str | None,
    facts: ResolutionFacts,
) -> str | None:
    """Return the innermost enclosing declaration that is a type (for self receivers)."""
    if not enclosing_qualified_name:
        return None
    segments = enclosing_qualified_name.split(facts.separator)
    for end in reversed(range(1, len(segments) + 1)):
        prefix = facts.separator.join(segments[:end])
        for symbol_id in facts.exact_targets_for(prefix):
            if facts.kinds.get(symbol_id) in _TYPE_KINDS:
                return prefix
    return None


def _namespace_prefixes(namespace: str | None, separator: str) -> list[str]:
    """Return a namespace and every ancestor namespace, innermost first."""
    if not namespace:
        return []
    segments = namespace.split(separator)
    return [separator.join(segments[: index + 1]) for index in reversed(range(len(segments)))]


def resolve_reference(
    *,
    name: str,
    qualified_text: str | None,
    receiver_text: str | None,
    start_byte: int,
    enclosing_qualified_name: str | None,
    facts: ResolutionFacts,
    namespace: str | None = None,
    imported_namespaces: Sequence[str] = (),
    aliases: Mapping[str, str] | None = None,
    declared_type_of: Mapping[str, tuple[str, bool]] | None = None,
    receiver_call: str | None = None,
    return_type_of: Mapping[str, str] | None = None,
    self_receivers: Sequence[str] = (),
    receiver_is_self: bool = False,
    receiver_rebound: bool = False,
    receiver_bound_locally: bool = False,
    receiver_call_bound_locally: bool = False,
) -> ResolvedReference:
    """Bind one reference to a declaration, or report it ambiguous/unresolved.

    Proof-carrying strategies run before scope-narrowing ones, so a reference is never
    downgraded to `SCOPED` when the syntax already determined it.
    """
    separator = facts.separator
    alias_map = aliases or {}
    declared_types = declared_type_of or {}

    # 1. The source names a fully-qualified declaration outright. A dotted chain
    # rooted at a locally bound name is attribute access on a value, never a
    # qualified declaration name, so it gets no name-shaped proof.
    if qualified_text and not receiver_bound_locally:
        resolved_alias = alias_map.get(qualified_text.split(separator)[0])
        dotted = qualified_text
        if resolved_alias is not None:
            remainder = qualified_text.split(separator)[1:]
            dotted = separator.join([resolved_alias, *remainder])
        exact_id = _unique(facts.exact_targets_for(dotted))
        if exact_id is not None:
            return _exact(exact_id)
        # 2. The dotted name is an unambiguous suffix of one qualified name.
        suffix_id = _unique(facts.targets_for(dotted))
        if suffix_id is not None:
            return _exact(suffix_id)

    # 4. The receiver's type is syntactically known, so the member is determined.
    if receiver_text or receiver_call:
        type_qualified_name: str | None = None
        if receiver_text is not None and receiver_text in self_receivers and receiver_is_self:
            if receiver_rebound:
                # A reassigned `self`/`cls` holds whatever was assigned; its typed
                # binding (if any) is handled below, spelling proves nothing here.
                declared = declared_types.get(receiver_text)
                if declared is not None:
                    type_name, annotated = declared
                    resolve = _resolve_type_name if annotated else _resolve_type_name_strict
                    type_qualified_name = resolve(type_name, facts)
            else:
                # A structurally proven `self`/`cls` denotes the enclosing type.
                type_qualified_name = _enclosing_type_qualified_name(
                    enclosing_qualified_name, facts
                )
        elif receiver_call is not None:
            # A factory-call receiver is typed by an explicit return annotation; a
            # call that names an unshadowed, uncontested type is a constructor.
            annotated_return = (return_type_of or {}).get(receiver_call)
            if annotated_return is not None:
                type_qualified_name = _resolve_type_name(annotated_return, facts)
            if type_qualified_name is None and not receiver_call_bound_locally:
                type_qualified_name = _resolve_type_name_strict(
                    receiver_call.split(separator)[-1], facts
                )
        elif receiver_text is not None:
            declared = declared_types.get(receiver_text)
            if declared is not None:
                type_name, annotated = declared
                # Constructor-derived bindings carry no annotation, so their type
                # name must survive the strict shadow check.
                resolve = _resolve_type_name if annotated else _resolve_type_name_strict
                type_qualified_name = resolve(type_name, facts)
            if type_qualified_name is None and not receiver_bound_locally:
                # A receiver that *is* an unshadowed type name (static access).
                type_qualified_name = _resolve_type_name_strict(
                    receiver_text.split(separator)[-1], facts
                )
        if type_qualified_name is not None:
            member_id = _resolve_member_on_type(type_qualified_name, name, facts)
            if member_id is not None:
                return _exact(member_id)

    candidates = facts.targets_for(name)

    # 3. Namespace and import scope narrow same-name candidates to one.
    if len(candidates) > 1:
        visible = {
            f"{prefix}{separator}{name}"
            for prefix in (
                *_namespace_prefixes(namespace, separator),
                *imported_namespaces,
                *alias_map.values(),
            )
        }
        if visible:
            narrowed = [
                symbol_id
                for symbol_id in candidates
                if facts.qualified_names.get(symbol_id) in visible
            ]
            scoped_id = _unique(narrowed)
            if scoped_id is not None:
                return _scoped(scoped_id)

    # 5. The enclosing type declares exactly one member with this name.
    if len(candidates) > 1 and enclosing_qualified_name:
        segments = enclosing_qualified_name.split(separator)
        for depth in reversed(range(1, len(segments) + 1)):
            container = separator.join(segments[:depth])
            member_id = _unique(facts.exact_targets_for(f"{container}{separator}{name}"))
            if member_id is not None and member_id in candidates:
                return _scoped(member_id)

    return resolve_name_only(candidates)


def resolve_name_only(candidates: Sequence[str]) -> ResolvedReference:
    """A unique workspace-wide name match is only a syntactic heuristic."""
    unique_id = _unique(candidates)
    if unique_id is not None:
        return ResolvedReference(unique_id, Confidence.MEDIUM, ResolutionMethod.UNIQUE_NAME)

    return _AMBIGUOUS if candidates else _UNRESOLVED


def resolve_constructor(
    target: ResolvedReference,
    arguments: int,
    facts: ResolutionFacts,
    lookup: Callable[[str], Symbol | None],
) -> ResolvedReference:
    """Refine a proven type only when a single explicit constructor fits."""
    type_id = target.to_symbol_id
    if (
        not type_id
        or target.resolution not in (ResolutionMethod.EXACT, ResolutionMethod.SCOPED)
        or facts.kinds.get(type_id) not in (SymbolKind.CLASS, SymbolKind.STRUCT)
    ):
        return target
    owner = facts.qualified_names[type_id]
    name = owner.rpartition(facts.separator)[2]
    constructor_id = _unique(facts.exact_targets_for(f"{owner}{facts.separator}{name}"))
    if not constructor_id or facts.kinds.get(constructor_id) != SymbolKind.CONSTRUCTOR:
        return target
    constructor = lookup(constructor_id)
    declaration = lookup(type_id)
    if (
        not constructor
        or constructor.container_id != type_id
        or constructor.language != "csharp"
        or not declaration
        or not re.match(
            rf"^(?:\w+\s+)*(?:class|struct)\s+{re.escape(name)}\s*[{{:]",
            declaration.signature or "",
        )
    ):
        return target
    header = re.match(
        rf"(?:public|internal)\s+{re.escape(name)}\s*\(([\w.,?\s]*)\)",
        constructor.signature or "",
    )
    if header and "params" not in header[1].split():
        arity = header[1].count(",") + 1 if header[1].strip() else 0
        if arity == arguments:
            return _scoped(constructor_id)
    return target


@dataclass(frozen=True, slots=True)
class MethodCall:
    """An invocation with explicit receiver and argument evidence."""

    language: str
    arguments: int
    type_arguments: int
    receiver_type: str | None = None
    base: bool = False
    owner_base: str | None = None
    argument_names: tuple[str, ...] = ()
    direct_positional: bool = False
    instance: bool = False
    argument_kinds: tuple[str, ...] = ()

    def compatible(
        self, method: Symbol, facts: ResolutionFacts, argument_type: Callable[[str], str | None]
    ) -> bool:
        """Reject conflicts visible in a simple indexed first-line signature.

        Complex parameters, defaults and incomplete signatures do not establish
        arity. Overload elimination requires stronger evidence separately.
        """
        if method.language != self.language:
            return False
        signature = method.signature or ""
        header = re.search(
            rf"\b{re.escape(method.name)}\s*(?:<([\w,\s]+)>\s*)?\(([^()]*)\)", signature
        )
        # A single override in the current class can hide an inherited overload set.
        # Require simple, matching declared argument types before trusting this target.
        overloaded = (
            self.owner_base is not None
            and "override" in signature.split()
            and len(facts.targets_for(f"{self.owner_base}{facts.separator}{method.name}")) > 1
        )
        if header is None:
            return not self.type_arguments and not overloaded
        generics, parameters = header.groups()
        if self.type_arguments and (not generics or self.type_arguments != generics.count(",") + 1):
            return False
        if not parameters.strip():
            return self.arguments == 0
        if overloaded:
            expected = parameters.split(",")
            if len(expected) != self.arguments:
                return False
            for param, arg in zip(expected, self.argument_names, strict=True):
                match = re.fullmatch(r"\s*([\w.]+)\??\s+\w+\s*", param)
                if not match or match[1] != argument_type(arg):
                    return False
        if not re.fullmatch(r"[\w.,?\s]+", parameters) or "params" in parameters.split():
            return True
        return self.arguments == parameters.count(",") + 1


def _static_method(
    owner: str,
    name: str,
    candidates: Sequence[str],
    call: MethodCall,
    facts: ResolutionFacts,
    lookup: Callable[[str], Symbol | None],
) -> str | None:
    """Require one direct fixed-arity method on a plain static class."""
    if (
        not call.direct_positional
        or call.type_arguments
        or not name.isidentifier()
        or facts.exact_targets_for(f"{owner}.@{name}")
    ):
        return None
    parts = facts.exact_targets_for(owner)
    for key in parts:
        part = lookup(key)
        if (
            not part
            or part.kind != SymbolKind.CLASS
            or part.language != call.language
            or not re.fullmatch(
                rf"(?:(?:public|internal) )?static (?:partial )?class {re.escape(part.name)} \{{",
                part.signature or "",
            )
            or (len(parts) > 1 and "partial" not in (part.signature or "").split())
        ):
            return None
    # A single simple type argument is safe inside a parameter. Reject nested
    # commas, defaults, parameter modifiers, attributes and generic methods.
    target = None
    for key in candidates:
        method = lookup(key)
        if (
            not method
            or method.kind != SymbolKind.METHOD
            or method.language != call.language
            or method.container_id not in parts
        ):
            return None
        header = re.match(
            r"(?:(?:public|internal|private) )?static [\w.?,<> ]+ "
            rf"{re.escape(name)} ?\(([^()]*)\)",
            " ".join((method.signature or "").split()),
        )
        if not header:
            return None
        parameters = header[1].split(",") if header[1].strip() else []
        if not all(re.fullmatch(r" *[\w.]+(?:<[\w.?]+>)?\?? +\w+ *", p) for p in parameters):
            return None
        if len(parameters) == call.arguments:
            if target:
                return None
            target = key
    return target


def _partial_method(
    owner: str,
    name: str,
    candidates: Sequence[str],
    call: MethodCall,
    argument_bound: bool,
    imports: Sequence[str],
    aliases: Mapping[str, str],
    facts: ResolutionFacts,
    lookup: Callable[[str], Symbol | None],
) -> str | None:
    """Check all parts before leaving a nested class or matching a property argument."""
    if not call.direct_positional or call.type_arguments or not name.isidentifier():
        return None
    if facts.exact_targets_for(f"{owner}.@{name}"):
        return None
    outer, _, inner = owner.rpartition(".")
    methods = candidates or facts.exact_targets_for(f"{outer}.{name}")
    if not candidates and (not outer or len(methods) != 1):
        return None
    parts = facts.exact_targets_for(owner)
    parents = facts.exact_targets_for(outer) if not candidates else ()
    for key in parts:
        part = lookup(key)
        if not part or part.kind != SymbolKind.CLASS or part.language != call.language:
            return None
        header = re.fullmatch(
            rf"(?:(?:public|internal|private) )?partial class {re.escape(inner)}"
            r"(?: : (I(?:Async)?Disposable))? \{",
            part.signature or "",
        )
        if not header:
            return None
        # The framework disposal interfaces cannot contribute class members.
        if (base := header[1]) and (
            candidates
            or "System" not in imports
            or base in aliases
            or facts.targets_for(base)
            or facts.targets_for(f"@{base}")
        ):
            return None
        if not candidates and part.container_id not in parents:
            return None
    if not candidates:
        # Even a class without an explicit base inherits System.Object.
        if name in {
            "Equals",
            "ReferenceEquals",
            "GetType",
            "GetHashCode",
            "ToString",
            "MemberwiseClone",
            "Finalize",
        }:
            return None
        return _static_method(outer, name, methods, call, facts, lookup)

    return _property_overload(owner, name, candidates, parts, call, argument_bound, facts, lookup)


def _property_overload(
    owner: str,
    name: str,
    candidates: Sequence[str],
    parts: Sequence[str],
    call: MethodCall,
    argument_bound: bool,
    facts: ResolutionFacts,
    lookup: Callable[[str], Symbol | None],
) -> str | None:
    """Match an unshadowed property, a string literal and an optional boolean literal."""
    if (
        argument_bound
        or not call.argument_kinds
        or call.argument_kinds[0] != "identifier"
        or call.argument_kinds[1] not in ("string_literal", "interpolated_string_expression")
        or (call.arguments == 3 and call.argument_kinds[2] != "boolean_literal")
    ):
        return None
    arg = call.argument_names[0]
    prop_id = _unique(facts.exact_targets_for(f"{owner}.{arg}"))
    prop = lookup(prop_id) if prop_id else None
    if (
        not prop
        or prop.kind != SymbolKind.PROPERTY
        or prop.container_id not in parts
        or facts.exact_targets_for(f"{owner}.@{arg}")
        or not (decl := re.match(rf"public (\w+) {re.escape(arg)} =>", prop.signature or ""))
        or decl[1] == "dynamic"
    ):
        return None
    # Require the property and every overload in the same declaration so the
    # simple type names share scope. Only a trailing bool may be omitted.
    target = None
    for key in candidates:
        method = lookup(key)
        if (
            not method
            or method.kind != SymbolKind.METHOD
            or method.container_id != prop.container_id
        ):
            return None
        match = re.match(
            rf"private void {re.escape(name)}\(((?:\w+ \w+, )*string \w+), "
            r"bool \w+ = (?:false|true)\)",
            method.signature or "",
        )
        if not match:
            return None
        parameters = match[1].split(", ")
        if len(parameters) == 2 and parameters[0].split()[0] == decl[1]:
            if target:
                return None
            target = key
    return target


def _interface_member(
    owners: Sequence[str],
    methods: Sequence[str],
    arity: int,
    lookup: Callable[[str], Symbol | None],
) -> str | None:
    """Distinguish I<T> from I<T,U> by the declaration owning the method."""
    matches = []
    for owner in owners:
        interface = lookup(owner)
        if (
            not interface
            or interface.kind != SymbolKind.INTERFACE
            or interface.language != "csharp"
        ):
            return None
        header = re.search(
            rf"\binterface\s+{re.escape(interface.name)}\s*<([\w,\s]+)>",
            interface.signature or "",
        )
        if not header:
            return None
        if header[1].count(",") + 1 == arity:
            matches.append(owner)
    selected = _unique(matches)
    if not selected:
        return None
    return _unique(
        [key for key in methods if (symbol := lookup(key)) and symbol.container_id == selected]
    )


def _sequence_extension(
    name: str,
    receiver: str,
    sequence: tuple[str, str],
    scalar: str | None,
    language: str,
    imports: Sequence[str],
    aliases: Mapping[str, str],
    facts: ResolutionFacts,
    lookup: Callable[[str], Symbol | None],
) -> str | None:
    """Check a unique interface extension constrained to a known enumerable element."""
    collection, element = sequence
    syntax = reference_syntax(language)
    if (
        not syntax
        or scalar not in syntax.scalar_names
        or facts.targets_for(f"@{name}")
        or "System.Collections.Generic" not in imports
        or any(key in aliases for key in (receiver, collection, element, "IEnumerable"))
        or any(
            facts.kinds.get(key) in _TYPE_KINDS
            for spelling in (collection, "IEnumerable")
            for key in facts.targets_for(spelling)
        )
    ):
        return None
    target = _unique(facts.targets_for(name))
    owner = _resolve_type_name(receiver, facts)
    if not owner or not target or not receiver.isidentifier():
        return None
    namespace = owner.rpartition(".")[0]
    if namespace not in imports or _resolve_type_name(element, facts) != f"{namespace}.{element}":
        return None
    key = _unique(facts.exact_targets_for(owner))
    interface = lookup(key) if key else None
    method = lookup(target)
    if (
        not interface
        or interface.kind != SymbolKind.INTERFACE
        or interface.language != language
        or not re.fullmatch(
            rf"(?:(?:public|internal) )?interface {re.escape(receiver)} \{{",
            interface.signature or "",
        )
        or not method
        or method.kind != SymbolKind.METHOD
        or not method.container_id
        or method.language != language
        or not re.match(
            rf"(?:public|internal) static \w+ {re.escape(name)}<(\w+)>"
            rf"\(this {re.escape(receiver)} \w+, "
            rf"\1 \w+, {scalar} \w+\) where \1 : IEnumerable<{re.escape(element)}>(?:$| \{{| =>)",
            method.signature or "",
        )
    ):
        return None
    container = lookup(method.container_id)
    if (
        not container
        or container.kind != SymbolKind.CLASS
        or container.qualified_name != f"{namespace}.{container.name}"
        or not re.fullmatch(
            rf"(?:(?:public|internal) )?static class {re.escape(container.name)} \{{",
            container.signature or "",
        )
    ):
        return None
    return target


def _reduced_extension(
    name: str,
    receiver_type: str,
    enclosing: str,
    imports: Sequence[str],
    call: MethodCall,
    facts: ResolutionFacts,
    lookup: Callable[[str], Symbol | None],
) -> str | None:
    """Match a simple extension in the caller's namespace or a visible import.

    Value types have no user-defined base class. An existing member,
    a competing declaration or an incomplete signature defeats the proof.
    """
    if call.type_arguments or call.arguments > 1 or not receiver_type.isidentifier():
        return None
    if name in {
        "ToString",
        "Equals",
        "GetHashCode",
        "GetType",
        "CompareTo",
        "HasFlag",
        "GetTypeCode",
    }:
        return None
    caller = _enclosing_type_qualified_name(enclosing, facts)
    if not caller:
        return None
    local = caller.rpartition(".")[0]
    visible = {local, *imports}
    candidates = facts.targets_for(name)
    if not candidates:
        return None
    syntax = reference_syntax(call.language)
    scalar = syntax is not None and receiver_type in syntax.scalar_names
    if scalar:
        if call.arguments:
            return None
        declaration = None
    else:
        owner = _resolve_type_name(receiver_type, facts)
        if not owner or facts.exact_targets_for(f"{owner}.{name}"):
            return None
        type_id = _unique(facts.exact_targets_for(owner))
        if not type_id or facts.kinds.get(type_id) not in (SymbolKind.ENUM, SymbolKind.STRUCT):
            return None
        declaration = lookup(type_id)
        if not declaration or declaration.language != call.language:
            return None
        if declaration.kind == SymbolKind.STRUCT and not re.fullmatch(
            rf"(?:(?:public|internal|readonly)\s+)*struct\s+{re.escape(receiver_type)}\s*(?:\{{.*)?",
            declaration.signature or "",
        ):
            return None
        if owner.rpartition(".")[0] not in visible:
            return None
    # A same-named imported extension may accept a different argument type.
    if call.arguments and (not call.argument_names or len(candidates) != 1):
        return None
    target = None
    for candidate in candidates:
        if facts.kinds.get(candidate) != SymbolKind.METHOD:
            continue
        container = facts.qualified_names[candidate].rpartition(".")[0]
        scope = container.rpartition(".")[0]
        if scope not in visible and not (
            scalar
            or local.startswith(scope + ".")
            or any(scope.endswith("." + ns) for ns in imports)
        ):
            continue
        method = lookup(candidate)
        if not method or method.language != call.language:
            return None
        if scalar or scope not in visible:
            if re.match(
                r"(?:public|internal|private|protected)\s+[\w.?]+\s+\w+\s*\(",
                method.signature or "",
            ):
                continue
            if scope not in visible:
                return None
        match = re.match(
            rf"(public|internal|private)\s+static\s+[\w.?]+\s+{re.escape(name)}"
            r"\s*\(\s*this\s+(\w+)\s+@?\w+((?:\s*,\s*[\w.?]+\s+@?\w+)*)\s*\)",
            method.signature or "",
        )
        if not match:
            return None
        if match[2] != receiver_type:
            # Even a different spelling can accept a scalar via an alias or boxing.
            if scalar:
                return None
            continue
        if (
            target
            or match[3].count(",") != call.arguments
            or (match[1] == "private" and caller != container)
        ):
            return None
        if call.arguments:
            if (
                not declaration
                or declaration.kind != SymbolKind.ENUM
                or not re.fullmatch(rf"\s*,\s*{re.escape(receiver_type)}\s+@?\w+", match[3])
            ):
                return None
            root, _, member = call.argument_names[0].partition(".")
            if root != receiver_type or not member.isidentifier():
                return None
            field = _unique(facts.exact_targets_for(f"{owner}.{member}"))
            if not field or facts.kinds.get(field) != SymbolKind.CONSTANT:
                return None
        target = candidate
    return target


def _string_property(
    pair: tuple[str, str],
    enclosing: str,
    facts: ResolutionFacts,
    lookup: Callable[[str], Symbol | None],
) -> bool:
    """Require one readonly field on a partial class and a same-namespace string property."""
    owner = _enclosing_type_qualified_name(enclosing, facts)
    if not owner or any(
        facts.kinds.get(key) in _TYPE_KINDS
        for spelling in ("var", "@var")
        for key in facts.targets_for(spelling)
    ):
        return False
    namespace, _, name = owner.rpartition(".")
    for key in facts.exact_targets_for(owner):
        part = lookup(key)
        if not part or not re.fullmatch(
            rf"(?:(?:public|internal)\s+)?partial class {re.escape(name)} \{{", part.signature or ""
        ):
            return False
    field_name, member = pair
    field_id = _resolve_member_on_type(owner, field_name, facts)
    field = lookup(field_id) if field_id else None
    if not field or field.kind != SymbolKind.FIELD:
        return False
    header = re.fullmatch(
        rf"private readonly (\w+) {re.escape(field_name)};", field.signature or ""
    )
    if not header:
        return False
    target = _resolve_type_name(header[1], facts)
    if not target or target.rpartition(".")[0] != namespace:
        return False
    property_id = _resolve_member_on_type(target, member, facts)
    prop = lookup(property_id) if property_id else None
    return bool(
        prop
        and prop.kind == SymbolKind.PROPERTY
        and prop.signature == f"public string {member} {{ get; }}"
    )


def resolve_method_call(
    *,
    name: str,
    call: MethodCall,
    local_function: Symbol | None,
    indexed_property: tuple[str, str] | None,
    receiver_arity: int,
    imports: Sequence[str],
    collection: tuple[str, str, int] | None,
    argument_root_bound: bool,
    argument_sequence: tuple[str, str] | None,
    argument_type: Callable[[str], str | None],
    lookup: Callable[[str], Symbol | None] | None,
    receiver: str | None,
    receiver_type: str | None,
    receiver_is_self: bool,
    bound: bool,
    enclosing: str | None,
    aliases: Mapping[str, str],
    facts: ResolutionFacts,
) -> ResolvedReference:
    """A method must belong to the selected receiver, even for a unique name."""
    if local_function is not None and call.compatible(local_function, facts, argument_type):
        return _scoped(local_function.id)
    own = receiver is None or receiver_is_self
    method_id: str | None = None
    if collection and "System.Collections.Generic" in imports:
        sequence, element, arity = collection
        if (
            "var" not in aliases
            and sequence not in aliases
            and element not in aliases
            and not any(
                facts.kinds.get(key) in _TYPE_KINDS
                for spelling in ("var", sequence)
                for key in facts.targets_for(spelling)
            )
        ):
            caller = _enclosing_type_qualified_name(enclosing, facts)
            visible = {*imports, caller.rpartition(".")[0] if caller else ""}
            owners = [
                key for key in facts.targets_for(element) if facts.kinds.get(key) in _TYPE_KINDS
            ]
            scopes = {facts.qualified_names[key].rpartition(".")[0] for key in owners}
            if (
                len(scopes) == 1
                and scopes <= visible
                and (len(owners) == 1 or arity)
                and (not arity or all(facts.kinds[key] == SymbolKind.INTERFACE for key in owners))
            ):
                receiver_type, receiver_arity = element, arity
    if own:
        if receiver_is_self or not bound:
            owner = _enclosing_type_qualified_name(enclosing, facts)
            if owner is not None:
                candidates = facts.exact_targets_for(f"{owner}{facts.separator}{name}")
                method_id = _unique(candidates)
                if receiver is None and lookup and not method_id:
                    if call.instance:
                        method_id = _partial_method(
                            owner,
                            name,
                            candidates,
                            call,
                            argument_root_bound,
                            imports,
                            aliases,
                            facts,
                            lookup,
                        )
                    elif len(candidates) == 2:
                        method_id = _static_method(owner, name, candidates, call, facts, lookup)
    elif receiver is not None and (receiver_type or (not bound and not call.base)):
        root, sep, rest = (receiver_type or receiver).partition(facts.separator)
        type_name = aliases.get(root, root) + sep + rest
        # Resolve the full pair. A partial type can appear several times while
        # only one declaration in it provides this method.
        methods = facts.targets_for(f"{type_name}{facts.separator}{name}")
        method_id = _unique(methods)
        if receiver_arity and lookup and methods:
            owners = [
                key for key in facts.targets_for(type_name) if facts.kinds.get(key) in _TYPE_KINDS
            ]
            if any(facts.kinds[key] == SymbolKind.INTERFACE for key in owners):
                method_id = _interface_member(owners, methods, receiver_arity, lookup)
        if method_id is not None:
            owner = facts.qualified_names[method_id].rpartition(facts.separator)[0]
            allowed = {SymbolKind.CLASS} if call.base else _TYPE_KINDS
            if not any(
                facts.kinds.get(symbol) in allowed for symbol in facts.exact_targets_for(owner)
            ) or (call.base and owner == _enclosing_type_qualified_name(enclosing, facts)):
                method_id = None
    if (
        method_id is not None
        and facts.kinds.get(method_id) == SymbolKind.METHOD
        and (
            lookup is None
            or ((method := lookup(method_id)) and call.compatible(method, facts, argument_type))
        )
    ):
        return _scoped(method_id) if own or call.base or collection else _exact(method_id)
    if (
        argument_sequence
        and receiver_type
        and not receiver_arity
        and lookup
        and not own
        and not call.base
        and not call.type_arguments
        and (
            extension := _sequence_extension(
                name,
                receiver_type,
                argument_sequence,
                argument_type(call.argument_names[1]),
                call.language,
                imports,
                aliases,
                facts,
                lookup,
            )
        )
    ):
        return _scoped(extension)
    if (
        indexed_property
        and enclosing
        and lookup
        and "var" not in aliases
        and "@var" not in aliases
        and _string_property(indexed_property, enclosing, facts, lookup)
    ):
        receiver_type = "char"
    if (
        receiver_type
        and not own
        and not call.base
        and enclosing
        and lookup
        and receiver_type not in aliases
        and not argument_root_bound
        and (
            extension := _reduced_extension(
                name, receiver_type, enclosing, imports, call, facts, lookup
            )
        )
    ):
        return _scoped(extension)
    candidates = facts.targets_for(name)
    return _AMBIGUOUS if len(candidates) > 1 else _UNRESOLVED
