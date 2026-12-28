"""Bidirectional breadth-first search over a bounded sample of directed calls."""

from collections.abc import Collection
from pathlib import Path

from synapse.core.index import ReadProjections, is_symbol_handle, symbol_handle
from synapse.core.languages import is_call_usage
from synapse.core.models import Relation, RelationKind, Symbol
from synapse.core.navigation.budget import DropStep, enforce_budget
from synapse.core.navigation.path_source import path_excerpts
from synapse.core.navigation.traversal import edge_sort_key, edge_trust
from synapse.core.semantics import CallBatch, bind
from synapse.core.watch import PathOwners, SemanticWorkspace

MAX_HOPS = 5
MAX_NODES = 64
MAX_ROWS = 128
MAX_OUTGOING_SCAN = 1024

type Chain = list[tuple[Symbol, Relation]]


def _resolve(reads: ReadProjections, key: str) -> Symbol | None:
    if is_symbol_handle(key):
        return reads.get_symbols_by_handles([key]).get(key)
    return reads.get_symbols_by_ids([key]).get(key)


def _backend_neighbors(
    reads: ReadProjections,
    calls: CallBatch,
    node: Symbol,
    reverse: bool,
    limits: set[str],
    targets: Collection[str],
    coverage: dict[str, object],
    bodies: dict[str, Symbol],
) -> list[Relation]:
    candidates = calls.candidates(node, reverse, MAX_ROWS if reverse else MAX_OUTGOING_SCAN)
    if candidates is None:
        limits.add("fanin" if reverse else "fanout")
        return []
    rows = []
    for fact in candidates:
        binding = bind(reads, fact, calls.snapshot)
        edge = binding.call_site
        if edge is None:
            coverage[binding.gap or "unindexed-site"] = True
        elif (edge.to_symbol_id if reverse else edge.from_symbol_id) == node.id:
            if binding.source_owner is not None:
                bodies[edge.id] = binding.source_owner
            rows.append(edge)
    rows.sort(key=lambda edge: (edge.start_line or 0, edge.id))
    if len(rows) > MAX_ROWS:
        limits.add("fanout")
        rows.sort(key=lambda edge: edge.to_symbol_id not in targets)
    return rows[:MAX_ROWS]


def _neighbors(
    reads: ReadProjections,
    node: Symbol,
    reverse: bool,
    languages: dict[str, str],
    limits: set[str],
    *,
    targets: Collection[str] = (),
) -> list[Relation]:
    rows, capped = reads.path_relations(
        node.id,
        reverse=reverse,
        targets=targets,
        limit=MAX_ROWS,
        outgoing_scan=MAX_OUTGOING_SCAN,
    )
    if capped:
        limits.add("fanin" if reverse else "fanout")
    eligible = [
        row
        for row in rows
        if row.kind is RelationKind.REFERENCES
        and edge_trust(row) in ("exact", "scoped")
        and row.start_line is not None
    ]
    missing = {row.from_file_path for row in eligible if row.from_file_path not in languages}
    if missing:
        languages.update(reads.languages_by_path(sorted(missing)))
    return [
        edge
        for edge in sorted(eligible, key=edge_sort_key)
        if is_call_usage(languages.get(edge.from_file_path), edge.usage_kind)
    ]


def _inside(edge: Relation, caller: Symbol, bodies: dict[str, Symbol] | None = None) -> bool:
    if bodies:
        caller = bodies.get(edge.id, caller)
    return (
        edge.from_file_path == caller.file_path
        and edge.start_line is not None
        and caller.start_line <= edge.start_line <= caller.end_line
    )


def _search(
    reads: ReadProjections,
    start: Symbol,
    end: Symbol,
    coverage: dict[str, object],
    *,
    max_hops: int,
    max_nodes: int,
    excluded: set[str],
    calls: CallBatch | None,
    bodies: dict[str, Symbol],
) -> tuple[Chain, int, set[str]]:
    # Each entry stores a forward-oriented path, even on the destination side.
    left: dict[str, Chain] = {start.id: []}
    right: dict[str, Chain] = {end.id: []}
    symbols = {start.id: start, end.id: end}
    forward, backward = [start], [end]
    limits: set[str] = set()
    languages: dict[str, str] = {}
    result: Chain = []
    end_visited = False
    depth = 0
    while depth < max_hops:
        reverse = not forward or ("fanin" not in limits and len(backward) < len(forward))
        layer = backward if reverse else forward
        other = left if reverse else right
        end_visited |= reverse
        remaining = max_nodes - len(symbols)
        pending: dict[str, list[tuple[Symbol, Relation]]] = {}
        for node in layer:
            neighbors = (
                _neighbors(reads, node, reverse, languages, limits, targets=other.keys())
                if calls is None
                else _backend_neighbors(
                    reads, calls, node, reverse, limits, other.keys(), coverage, bodies
                )
            )
            for edge in neighbors:
                key = edge.from_symbol_id if reverse else edge.to_symbol_id
                if not key or key in excluded or (not reverse and not _inside(edge, node, bodies)):
                    continue
                if key in other:
                    caller, callee = (symbols[key], node) if reverse else (node, symbols[key])
                    if _inside(edge, caller, bodies):
                        result = [*left[caller.id], (callee, edge), *right[callee.id]]
                        break
                elif key not in symbols:
                    pending.setdefault(key, []).append((node, edge))
            if result:
                break
            # Discard the whole speculative layer before loading any symbols.
            # A popular callee must leave room to continue from the source.
            if reverse and ("fanin" in limits or len(pending) > remaining // 2):
                limits.add("fanin")
                break
        if result or not forward:
            break
        if reverse and "fanin" in limits:
            continue
        if len(pending) > remaining:
            limits.add("nodes")
        ids = list(pending)[:remaining]
        if not ids:
            # One final reverse join can recover a call omitted by the
            # forward cap. Do not load another layer or retry a capped side.
            if not reverse and "fanout" in limits and "fanin" not in limits:
                forward.clear()
                continue
            break
        batch = reads.get_symbols_by_ids(ids)
        layer.clear()
        for key in ids:
            neighbor = batch.get(key)
            if neighbor is None:
                coverage["missing_endpoint"] = True
                continue
            for node, edge in pending[key]:
                if reverse:
                    if not _inside(edge, neighbor, bodies):
                        continue
                    right[key] = [(node, edge), *right[node.id]]
                else:
                    left[key] = [*left[node.id], (neighbor, edge)]
                symbols[key] = neighbor
                layer.append(neighbor)
                break
        if not layer:
            break
        depth += 1
    else:
        limits.add("depth")
    visited = len(symbols) - int(not end_visited and not result)
    return result, visited, limits


def _route(
    reads: ReadProjections,
    start: Symbol,
    via: Symbol | None,
    end: Symbol,
    coverage: dict[str, object],
    calls: CallBatch | None,
    bodies: dict[str, Symbol],
) -> Chain:
    # Reserve one hop and one symbol for the final leg. Never cross the destination
    # early or revisit a node on the chosen prefix.
    reserve = int(via is not None)
    path, visited, limits = _search(
        reads,
        start,
        via or end,
        coverage,
        max_hops=MAX_HOPS - reserve,
        max_nodes=MAX_NODES - reserve,
        excluded={end.id} if via else set(),
        calls=calls,
        bodies=bodies,
    )
    if via is not None and path:
        tail, visits, hits = _search(
            reads,
            via,
            end,
            coverage,
            max_hops=MAX_HOPS - len(path),
            max_nodes=MAX_NODES - visited + 1,
            excluded={start.id, *(node.id for node, _ in path[:-1])},
            calls=calls,
            bodies=bodies,
        )
        visited += visits - 1  # The two searches share the intermediate.
        limits.update(hits)
        if tail:
            path.extend(tail)
        else:
            coverage["failed_leg"] = "via-end"
            path = []
    elif via is not None:
        coverage["failed_leg"] = "start-via"
    coverage["visited"] = visited
    coverage["limits_hit"] = sorted(limits)
    return path


def _missing_path(status: str, budget: int, reason: str | None = None) -> str:
    def missing(meta: dict[str, object]) -> dict[str, object]:
        coverage: dict[str, object] = {"scope": "verified-backend-calls", "exhaustive": False}
        if reason:
            coverage["reason"] = reason
        return {
            "status": status,
            "coverage": coverage,
            "payload_complete": False,
            "budget": meta,
        }

    return enforce_budget(missing, (), missing, token_budget=budget)


def _outside_build(
    calls: CallBatch | None, start: Symbol, via: Symbol | None, end: Symbol
) -> list[str]:
    if calls is None or calls.selected_files is None:
        return []
    return [
        role
        for role, node in (("start", start), ("via", via), ("end", end))
        if node is not None and node.file_path not in calls.selected_files
    ]


def inspect_call_path(
    reads: ReadProjections,
    start_key: str,
    end_key: str,
    token_budget: int,
    *,
    via_key: str | None = None,
    source_root: Path | None = None,
    workspace: SemanticWorkspace | PathOwners | None = None,
    scoped: bool = False,
) -> str:
    """Return one witnessed chain, never a partial chain or a claim of absence."""
    start = _resolve(reads, start_key)
    via = _resolve(reads, via_key) if via_key is not None else None
    end = _resolve(reads, end_key)
    if workspace is not None and (scoped or isinstance(workspace, PathOwners)):
        languages = {s.language for s in (start, via, end) if s is not None}
        if languages.isdisjoint(workspace.path_languages):
            workspace = None
        elif not languages.issubset(workspace.path_languages):
            return _missing_path("unavailable", token_budget)
        elif isinstance(workspace, PathOwners):
            claims = {
                workspace.owner_for(node.language, node.file_path)
                for node in (start, via, end)
                if node is not None
            }
            if len(claims) != 1 or None in claims:
                return _missing_path("unavailable", token_budget)
            (workspace,) = claims
    calls = workspace.calls() if workspace is not None else None
    if workspace is not None and calls is None:
        return _missing_path("unavailable", token_budget, workspace.failure_reason)
    coverage: dict[str, object] = {
        "scope": "indexed-exact-scoped-calls",
        "exhaustive": False,
        "max_hops": MAX_HOPS,
        "max_nodes": MAX_NODES,
        "rows_per_node": MAX_ROWS,
        "max_outgoing_scan": MAX_OUTGOING_SCAN,
        "visited": 0,
        "limits_hit": [],
    }
    if calls is not None:
        coverage.update(
            scope="verified-backend-calls",
            provider=calls.snapshot.provider,
            version=calls.snapshot.version,
            generation=calls.snapshot.generation,
            excluded_sites=dict(calls.excluded),
        )
    result: dict[str, object]
    bodies: dict[str, Symbol] = {}
    enriched: dict[str, object] = {}
    steps: list[DropStep] = []
    if start is None or end is None or (via_key is not None and via is None):
        selectors = {"start": start}
        if via_key is not None:
            selectors["via"] = via
        selectors["end"] = end
        result = {
            "status": "unknown-symbol",
            "missing": [key for key, symbol in selectors.items() if symbol is None],
        }
    elif start.id == end.id or (via is not None and via.id in (start.id, end.id)):
        result = {"status": "same-symbol"}
    elif outside := _outside_build(calls, start, via, end):
        coverage["outside_build"] = outside
        result = {"status": "outside-build"}
        enriched["payload_complete"] = False
    elif path := _route(reads, start, via, end, coverage, calls, bodies):
        nodes = [start, *(node for node, _ in path)]
        hops: list[dict[str, object]] = [
            {
                "file": site.from_file_path,
                "line": site.start_line,
                "use": site.usage_kind,
                **(
                    {"res": site.resolution, "conf": site.confidence}
                    if calls is None
                    else {"res": "backend", "column": site.start_byte_col}
                ),
            }
            for _, site in path
        ]
        result = {
            "status": "found",
            "nodes": [
                {
                    "h": symbol_handle(node.id),
                    "n": node.qualified_name or node.name,
                    "file": node.file_path,
                    "line": node.start_line,
                }
                for node in nodes
            ],
            "hops": hops,
        }
        if source_root is not None:
            sites = [
                (bodies.get(site.id, caller), site)
                for caller, (_, site) in zip(nodes[:-1], path, strict=True)
            ]
            detailed = [hop.copy() for hop in hops]
            excerpts = path_excerpts(reads, source_root, sites, detailed)
            omitted = sum("src" not in hop for hop in detailed)
            enriched = {
                "hops": detailed,
                "src": excerpts,
                "coverage": {**coverage, "source_omitted": omitted},
                "payload_complete": not omitted,
            }

            def drop_source() -> bool:
                enriched.clear()
                coverage["source_omitted"] = len(hops)
                return True

            steps.append(DropStep("source", drop_source))
    elif coverage.get("stale"):
        return _missing_path("stale", token_budget)
    else:
        result = {"status": "not-found"}

    def assemble(meta: dict[str, object]) -> dict[str, object]:
        return {
            **result,
            "coverage": coverage,
            "payload_complete": meta["complete"],
            **enriched,
            "budget": meta,
        }

    over_budget = False

    def minimal(meta: dict[str, object]) -> dict[str, object]:
        nonlocal over_budget
        over_budget = True
        meta["complete"] = False
        return {
            "status": "over-budget",
            "coverage": coverage,
            "payload_complete": False,
            "budget": meta,
        }

    wire = enforce_budget(assemble, steps, minimal, token_budget=token_budget)
    if steps and over_budget:
        # Even the drop metadata can crowd out a route that fits on its own.
        del coverage["source_omitted"]
        enriched["payload_complete"] = False
        wire = enforce_budget(assemble, (), minimal, token_budget=token_budget)
    if workspace is not None and calls is not None and workspace.current() != calls.snapshot:
        return _missing_path("stale", token_budget)
    return wire
