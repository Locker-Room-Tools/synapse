"""Conservative same-file function proofs for syntactically ambiguous calls."""

import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Sequence

from tree_sitter import Node

from synapse.core.models import Symbol, SymbolKind


def _binding_name(name: str) -> str:
    return unicodedata.normalize("NFC", name.removeprefix("r#"))


def local_function_targets(
    symbols: Sequence[Symbol],
    captures: Sequence[tuple[int, dict[str, list[Node]]]],
    file_scope_types: tuple[str, ...],
    package_calls: set[int] | None = None,
) -> dict[int, str]:
    """Accept only unshadowed bare calls in a function's own package or module."""
    if file_scope_types:
        scopes = [s for s in symbols if s.native_kind in file_scope_types]
        if len(scopes) != 1 or scopes[0].name == "_":
            return {}
    callables = {
        (s.start_byte, s.native_kind): s
        for s in symbols
        if s.kind in (SymbolKind.METHOD, SymbolKind.FUNCTION)
    }
    functions: dict[tuple[str | None, str], list[Symbol]] = defaultdict(list)
    for symbol in callables.values():
        if file_scope_types and symbol.container_id != scopes[0].id:
            continue
        if symbol.kind == SymbolKind.FUNCTION:
            functions[symbol.container_id, symbol.name].append(symbol)

    if not functions and package_calls is None:
        return {}
    names = {name for _, name in functions}
    calls = [
        (node, name)
        for _, match in captures
        for node in match.get("dispatch.local_function", ())
        if (name := (node.text or b"").decode("utf8", "replace")) in names
        or package_calls is not None
    ]
    if not calls:
        return {}
    bindings = {_binding_name(name) for _, name in calls}

    shadows: dict[str | None, set[str]] = defaultdict(set)
    barriers: set[str] = set()
    indirect: set[int] = set()
    attributed: set[int] = set()

    def enclosing(node: Node, *, call: bool = False) -> Symbol | None:
        parent = node.parent
        while parent is not None:
            if call and parent.id in indirect:
                return None
            if caller := callables.get((parent.start_byte, parent.type)):
                return caller
            parent = parent.parent
        return None

    for _, match in captures:
        for node in match.get("indirect", ()):
            indirect.add(node.id)
        for node in match.get("attributed", ()):
            attributed.add(node.start_byte)
        for node in match.get("barrier", ()):
            owner = enclosing(node)
            if owner is None:
                return {}
            barriers.add(owner.id)
        for node in match.get("shadow", ()) or match.get("shadow.outer", ()):
            # Destructuring can introduce several bindings in one pattern.
            pattern = (node.text or b"").decode("utf8", "replace")
            if pattern.isascii() and pattern.isidentifier():
                if pattern not in bindings:
                    continue
                relevant = {pattern}
            else:
                relevant = bindings.intersection(
                    re.findall(r"[\w\u0080-\U0010ffff]+", unicodedata.normalize("NFC", pattern))
                )
            if relevant:
                # A nested item binds its name in the enclosing function.
                owner = enclosing(node.parent if "shadow.outer" in match and node.parent else node)
                shadows[owner.id if owner else None].update(relevant)

    targets: dict[int, str] = {}
    for node, name in calls:
        caller = enclosing(node, call=True)
        if caller is None or caller.id in barriers or caller.start_byte in attributed:
            continue
        binding = _binding_name(name)
        if binding in shadows[None] or binding in shadows[caller.id]:
            continue
        candidates = functions.get((caller.container_id, name), ())
        if len(candidates) == 1 and candidates[0].start_byte not in attributed:
            targets[node.start_byte] = candidates[0].id
        elif not candidates and package_calls is not None:
            package_calls.add(node.start_byte)
    return targets


def _modifier_gaps(captures: Sequence[tuple[int, dict[str, list[Node]]]]) -> set[int]:
    """Recognize repeated identifiers in modifier slots, never an arbitrary ERROR."""
    candidates: dict[int, tuple[str, bytes]] = {}
    prefixes: dict[int, tuple[bytes, bytes]] = {}
    types: set[bytes] = set()
    for _, match in captures:
        if "extra_word" not in match:
            continue
        slot = "header_gap" if "header_gap" in match else "pointer_gap"
        gap = match[slot][0]
        extra = match["extra_word"][0]
        if gap.byte_range != extra.byte_range or extra.has_error:
            continue
        word = extra.text or b""
        if re.fullmatch(rb"[A-Z_][A-Z_0-9]+", word):
            candidates[gap.id] = (slot, word)
            if "return_word" in match:
                types.add(match["return_word"][0].text or b"")
        elif slot == "header_gap" and "return_word" in match:
            leading = match["return_word"][0]
            if leading.type == "type_identifier":
                prefixes[gap.id] = (leading.text or b"", word)
    counts = Counter(candidates.values())
    accepted = {key for key, token in candidates.items() if counts[token] >= 2}
    # A prefix can displace the real return type into an error node.
    builtins = {b"int", b"void", b"char", b"float", b"double"}
    known = Counter(prefix for prefix, word in prefixes.values() if word in builtins)
    for key, (prefix, word) in prefixes.items():
        if known[prefix] >= 2 and (word in builtins or word in types):
            accepted.add(key)
    return accepted


def _only_modifiers(node: Node, allowed: set[int]) -> bool:
    pending = [node]
    while pending:
        current = pending.pop()
        if current.is_missing:
            return False
        if current.is_error:
            if current.id not in allowed:
                return False
        else:
            pending.extend(child for child in current.children if child.has_error)
    return True


def ordered_function_targets(
    symbols: Sequence[Symbol],
    captures: Sequence[tuple[int, dict[str, list[Node]]]],
    indirect_ancestors: frozenset[str],
) -> dict[int, str]:
    """Resolve direct calls between non-overlapping top-level definitions."""
    definitions: dict[str, Symbol | None] = {}
    for symbol in symbols:
        if symbol.kind == SymbolKind.FUNCTION and symbol.container_id is None:
            definitions[symbol.name] = None if symbol.name in definitions else symbol

    nodes: dict[str, list[Node]] = defaultdict(list)
    for _, match in captures:
        for key, group in match.items():
            nodes[key].extend(group)
    eligible = {n.start_byte: n for n in nodes["top_function"] if not n.has_error}
    if nodes.get("extra_word") and (allowed := _modifier_gaps(captures)):
        for fn in nodes["top_function"]:
            if fn.has_error and _only_modifiers(fn, allowed):
                eligible[fn.start_byte] = fn
    if not eligible:
        return {}

    # A macro can introduce a local binding even if its own name differs.
    macros = {(n.text or b"").decode("utf8", "replace") for n in nodes["macro_name"]}
    blocked = set()
    if macros:
        for start, node in eligible.items():
            text = (node.text or b"").decode("utf8", "replace")
            if not macros.isdisjoint(re.findall(r"\w+", text)):
                blocked.add(start)

    starts = sorted(eligible)

    def owner(offset: int) -> int | None:
        pos = bisect_right(starts, offset) - 1
        if pos >= 0 and offset < eligible[starts[pos]].end_byte:
            return starts[pos]
        return None

    for node in nodes["barrier"]:
        frame = owner(node.start_byte)
        if frame is None:
            return {}
        blocked.add(frame)
    shadows: dict[int | None, set[str]] = defaultdict(set)
    for node in nodes["shadow"]:
        text = (node.text or b"").decode("utf8", "replace")
        shadows[owner(node.start_byte)].update(re.findall(r"[\w\u0080-\U0010ffff]+", text))

    resets = sorted(n.start_byte for n in nodes["reset"])
    targets: dict[int, str] = {}
    for node in nodes["dispatch.ordered_function"]:
        name = (node.text or b"").decode("utf8", "replace")
        target = definitions.get(name)
        if target is None or target.start_byte not in eligible or target.start_byte in blocked:
            continue
        caller = owner(node.start_byte)
        if caller is None or caller in blocked or target.start_byte > caller:
            continue
        if name in shadows[None] or name in shadows[caller]:
            continue
        before = bisect_left(resets, node.start_byte)
        if before and resets[before - 1] > target.start_byte:
            continue
        parent = node.parent
        while parent is not None and parent.type not in indirect_ancestors:
            if parent.id == eligible[caller].id:
                targets[node.start_byte] = target.id
                break
            parent = parent.parent
    return targets
