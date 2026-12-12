"""Conservative same-file function proofs for syntactically ambiguous calls."""

import re
import unicodedata
from collections import defaultdict
from collections.abc import Sequence

from tree_sitter import Node

from synapse.core.models import Symbol, SymbolKind


def local_function_targets(
    symbols: Sequence[Symbol],
    captures: Sequence[tuple[int, dict[str, list[Node]]]],
    file_scope_types: tuple[str, ...],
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

    shadows: dict[str | None, set[str]] = defaultdict(set)
    barriers: set[str | None] = set()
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
        for key in ("shadow", "barrier"):
            for node in match.get(key, ()):
                owner = enclosing(node)
                frame = owner.id if owner else None
                if key == "barrier":
                    barriers.add(frame)
                else:
                    # A pattern can introduce several names. Over-blocking a whole
                    # function is safer than assuming a destructuring form is inert.
                    pattern = (node.text or b"").decode("utf8", "replace")
                    shadows[frame].update(
                        re.findall(r"[\w\u0080-\U0010ffff]+", unicodedata.normalize("NFC", pattern))
                    )

    targets: dict[int, str] = {}
    if None in barriers:
        return targets
    for _, match in captures:
        for node in match.get("dispatch.local_function", ()):
            caller = enclosing(node, call=True)
            if caller is None or caller.id in barriers or caller.start_byte in attributed:
                continue
            name = (node.text or b"").decode("utf8", "replace")
            binding = unicodedata.normalize("NFC", name.removeprefix("r#"))
            if binding in shadows[None] or binding in shadows[caller.id]:
                continue
            candidates = functions.get((caller.container_id, name), ())
            if len(candidates) == 1 and candidates[0].start_byte not in attributed:
                targets[node.start_byte] = candidates[0].id
    return targets
