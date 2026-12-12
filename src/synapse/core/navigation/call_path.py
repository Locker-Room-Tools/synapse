"""Directed breadth-first search over a bounded sample of indexed call sites."""

from collections import deque

from synapse.core.index import ReadProjections, is_symbol_handle, symbol_handle
from synapse.core.languages import is_call_usage
from synapse.core.models import Relation, RelationKind, Symbol
from synapse.core.navigation.budget import enforce_budget
from synapse.core.navigation.traversal import edge_sort_key, edge_trust

MAX_HOPS = 5
MAX_NODES = 64
MAX_ROWS = 128


def _resolve(reads: ReadProjections, key: str) -> Symbol | None:
    if is_symbol_handle(key):
        return reads.get_symbols_by_handles([key]).get(key)
    return reads.get_symbols_by_ids([key]).get(key)


def _search(
    reads: ReadProjections, start: Symbol, end: Symbol, coverage: dict[str, object]
) -> list[tuple[Symbol, Relation]]:
    queue = deque([start])
    seen: dict[str, list[tuple[Symbol, Relation]]] = {start.id: []}
    limits: set[str] = set()
    languages: dict[str, str] = {}
    while queue:
        caller = queue.popleft()
        path = seen[caller.id]
        if len(path) == MAX_HOPS:
            limits.add("depth")
            continue
        rows = reads.outgoing_prefix(caller.id, limit=MAX_ROWS + 1)
        if len(rows) > MAX_ROWS:
            limits.add("fanout")
        if caller.file_path not in languages:
            languages.update(reads.languages_by_path([caller.file_path]))
        language = languages.get(caller.file_path)
        candidates: dict[str, Relation] = {}
        for edge in sorted(rows[:MAX_ROWS], key=edge_sort_key):
            target = edge.to_symbol_id
            if (
                target
                and target not in seen
                and edge.kind is RelationKind.REFERENCES
                and edge_trust(edge) in ("exact", "scoped")
                and edge.from_file_path == caller.file_path
                and edge.start_line is not None
                and caller.start_line <= edge.start_line <= caller.end_line
                and is_call_usage(language, edge.usage_kind)
            ):
                candidates.setdefault(target, edge)
        if end.id in candidates:
            seen[end.id] = [*path, (end, candidates[end.id])]
            break
        if not candidates:
            continue
        # Reserve one slot for the destination even when the frontier is full.
        capacity = MAX_NODES - 1 - len(seen)
        if len(candidates) > capacity:
            limits.add("nodes")
        ids = list(candidates)[:capacity]
        if not ids:
            continue
        symbols = reads.get_symbols_by_ids(ids)
        for key in ids:
            symbol = symbols.get(key)
            if symbol is None:
                coverage["missing_endpoint"] = True
                continue
            seen[key] = [*path, (symbol, candidates[key])]
            queue.append(symbol)
    coverage["visited"] = len(seen)
    coverage["limits_hit"] = sorted(limits)
    return seen.get(end.id, [])


def inspect_call_path(
    reads: ReadProjections, start_key: str, end_key: str, token_budget: int
) -> str:
    """Return one witnessed chain, never a partial chain or a claim of absence."""
    start = _resolve(reads, start_key)
    end = _resolve(reads, end_key)
    coverage: dict[str, object] = {
        "scope": "indexed-exact-scoped-calls",
        "exhaustive": False,
        "max_hops": MAX_HOPS,
        "max_nodes": MAX_NODES,
        "rows_per_node": MAX_ROWS,
        "visited": 0,
        "limits_hit": [],
    }
    result: dict[str, object]
    if start is None or end is None:
        result = {
            "status": "unknown-symbol",
            "missing": [key for key, symbol in (("start", start), ("end", end)) if symbol is None],
        }
    elif start.id == end.id:
        result = {"status": "same-symbol"}
    elif path := _search(reads, start, end, coverage):
        result = {
            "status": "found",
            "nodes": [
                {
                    "h": symbol_handle(node.id),
                    "n": node.qualified_name or node.name,
                    "file": node.file_path,
                    "line": node.start_line,
                }
                for node in [start, *(node for node, _ in path)]
            ],
            "hops": [
                {
                    "file": site.from_file_path,
                    "line": site.start_line,
                    "use": site.usage_kind,
                    "res": site.resolution,
                    "conf": site.confidence,
                }
                for _, site in path
            ],
        }
    else:
        result = {"status": "not-found"}

    def assemble(meta: dict[str, object]) -> dict[str, object]:
        return {**result, "coverage": coverage, "payload_complete": True, "budget": meta}

    def minimal(meta: dict[str, object]) -> dict[str, object]:
        meta["complete"] = False
        return {
            "status": "over-budget",
            "coverage": coverage,
            "payload_complete": False,
            "budget": meta,
        }

    return enforce_budget(assemble, (), minimal, token_budget=token_budget)
