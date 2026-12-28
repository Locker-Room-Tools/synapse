"""One-snapshot batch inspection of selected symbols with one-hop evidence."""

import json
import os
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Literal, get_args

from synapse.core.index import (
    PENDING_REFRESH_KEY,
    ReadProjections,
    SourceSlice,
    SymbolIndex,
    is_symbol_handle,
    is_test_path,
    read_verified_source_window,
    symbol_handle,
)
from synapse.core.languages import (
    call_usage_kinds,
    is_call_usage,
    reference_extraction,
    reference_limitations,
)
from synapse.core.models import Relation, RelationKind, Symbol, SymbolKind
from synapse.core.navigation.budget import (
    CHARS_PER_TOKEN,
    INSPECT_DEFAULT_TOKEN_BUDGET,
    INSPECT_MIN_TOKEN_BUDGET,
    PUBLIC_MAX_TOKEN_BUDGET,
    DropStep,
    clamp,
    enforce_budget,
    estimate_tokens_for_chars,
    serialize,
)
from synapse.core.navigation.call_definition import inline_java_calls, inspect_site, published_call
from synapse.core.navigation.call_path import _missing_path, inspect_call_path
from synapse.core.navigation.continuation import (
    continuation_token,
    looks_like_continuation,
    parse_continuation,
    source_fingerprint,
)
from synapse.core.navigation.line_window import inspect_line_window
from synapse.core.navigation.registrations import inspect_registrations
from synapse.core.navigation.render import FileTable, handle_hint, symbol_ref
from synapse.core.navigation.snippet import inspect_snippet
from synapse.core.navigation.traversal import one_hop
from synapse.core.semantics import Binding, Evidence, Snapshot, bind

if TYPE_CHECKING:
    from synapse.core.watch import PathOwners, SemanticWorkspace

InspectMode = Literal["default", "path", "snippet", "di", "compact"]
InspectFocus = Literal["default", "source", "callers", "callees", "impact", "structure"]

# Under pressure defer reductions of the requested evidence. Never sacrifice
# an entire symbol or source just to keep another optional group.
_PROTECTED: dict[InspectFocus, tuple[str, ...]] = {
    "source": ("source",),
    "callers": ("caller-group",),
    "callees": ("callee-group",),
    "impact": ("caller-group", "ref-in-group"),
    "structure": ("children", "sibling"),
}

MAX_SYMBOLS = 8
MAX_SOURCE_LINES = 40
# A continuation is the call's explicit ask and carries no relations, children,
# hypotheses, or head source, so it may spend most of the response budget: up to
# 256 lines before wire enforcement, degraded by deterministic halving to the
# same 10-line floor as head source, then honest omission. Passing a token alone
# maximizes the window; mixing it with fresh handles shares the budget and may
# shorten or omit it (the token stays valid — resend it alone for the full window).
MAX_CONTINUATION_LINES = 256
CONTINUATION_FLOOR_LINES = 10
MAX_GROUPS_PER_DIRECTION = 12
MAX_SITES_PER_GROUP = 3
MAX_CHILDREN = 12
MAX_SIBLINGS = 10
MAX_HYPOTHESES = 5
REDUCED_GROUPS = 6
REDUCED_CHILDREN = 5
# Deep-pressure floors: selected-symbol source outranks redundant relation groups, so
# callers/callees shrink to a compact navigation set — and neutral refs keep one group
# per direction — before any selected source is removed. The retained groups follow the
# existing best-evidence-first ordering, so a follow-up relation handle survives
# whenever relation evidence exists, regardless of call classification.
FLOOR_CALL_GROUPS = 2
FLOOR_REF_GROUPS = 1
# One C# extraction block costs ~330 bytes, so an unbounded union would let a polyglot
# workspace spend the whole budget on coverage. Omissions are reported explicitly.
MAX_EXTRACTION_LANGUAGES = 4


@dataclass(frozen=True, slots=True)
class InspectRequest:
    """One batch inspection request: compact handles or internal stable IDs."""

    symbols: tuple[str, ...]
    token_budget: int = INSPECT_DEFAULT_TOKEN_BUDGET
    line: int | None = None
    focus: InspectFocus = "default"
    mode: InspectMode = "default"
    column: int | None = None
    share_siblings: bool = False

    def __post_init__(self) -> None:
        if self.mode not in get_args(InspectMode):
            raise ValueError("invalid inspection mode")
        if self.column is not None:
            if self.mode != "snippet":
                raise ValueError("column requires snippet mode")
            if type(self.column) is not int or self.column < 1:
                raise ValueError("column must be a positive integer")
        if self.mode == "di" and (
            len(self.symbols) != 1
            or self.focus != "default"
            or self.line is not None
            or looks_like_continuation(self.symbols[0])
        ):
            raise ValueError("di requires one service token or interface alone")
        if self.mode == "compact" and (
            len(self.symbols) not in (1, 2, 3)
            or self.focus not in ("default", "source")
            or self.line is not None
            or any(looks_like_continuation(key) for key in self.symbols)
        ):
            raise ValueError(
                "compact requires 1-3 plain symbols and accepts only optional source focus. "
                "For 4-8 symbols omit mode or split the batch."
            )
        if self.mode == "path" and (
            len(self.symbols) not in (2, 3)
            or self.focus not in ("default", "source")
            or self.line is not None
            or any(looks_like_continuation(key) for key in self.symbols)
        ):
            raise ValueError(
                "path requires two or three ordered symbols and accepts only optional source focus"
            )
        if self.mode == "snippet" and self.line is None:
            raise ValueError("snippet requires a one-based call line")
        if self.focus not in get_args(InspectFocus):
            raise ValueError("invalid inspection focus")
        if self.focus != "default":
            if self.line is not None:
                raise ValueError("omit focus with line")
            if any(looks_like_continuation(key) for key in self.symbols) and (
                self.focus != "source" or len(self.symbols) != 1
            ):
                raise ValueError("pass src.next alone with optional source focus")
        if self.line is None:
            return
        if type(self.line) is not int or self.line < 1:
            raise ValueError("line must be a positive integer")
        if len(self.symbols) != 1 or looks_like_continuation(self.symbols[0]):
            raise ValueError("line requires exactly one symbol handle or stable ID")


@dataclass(slots=True)
class _Group:
    """References sharing one far endpoint and one call-evidence verdict."""

    endpoint_id: str | None
    endpoint_name: str | None
    endpoint_file: str | None
    sites: list[Relation]
    total_sites: int
    is_call: bool
    endpoint: Symbol | None = None


@dataclass(slots=True)
class _Selected:
    symbol: Symbol
    handle: str
    parent: Symbol | None = None
    children: list[Symbol] = field(default_factory=list)
    children_total: int = 0
    children_cap: int = MAX_CHILDREN
    siblings: list[Symbol] = field(default_factory=list)
    siblings_discovered: int = 0
    src: SourceSlice | None = None
    full_source: str | None = None
    src_max: int = MAX_SOURCE_LINES
    src_dropped: bool = False
    src_missing: bool = False
    src_stale: bool = False
    callers: list[_Group] = field(default_factory=list)
    callees: list[_Group] = field(default_factory=list)
    refs_in: list[_Group] = field(default_factory=list)
    refs_out: list[_Group] = field(default_factory=list)
    in_total: int = 0
    out_total: int = 0
    hypotheses: list[Relation] = field(default_factory=list)
    hypotheses_total: int = 0
    dropped: bool = False
    content_hash: str = ""


@dataclass(slots=True)
class _Continuation:
    """One validated source-continuation request and its bounded window."""

    token: str
    symbol: Symbol
    handle: str
    start_line: int
    src: SourceSlice
    content_hash: str
    src_max: int = MAX_CONTINUATION_LINES
    dropped: bool = False


def _build_groups(
    relations: list[Relation],
    *,
    endpoint_side: str,
    is_call_site: Callable[[Relation], bool],
    visible_last_line: int | None = None,
) -> list[_Group]:
    """Group references by far endpoint AND call evidence.

    Call-ness is part of the grouping key, so an endpoint that is both called and
    named in a type position yields two homogeneous groups. A non-call site can
    therefore never be carried into a call group by a neighbour.
    """
    grouped: dict[tuple[str, bool], _Group] = {}
    for relation in relations:
        fallback_name: str | None
        fallback_file: str | None
        if endpoint_side == "from":
            endpoint_id = relation.from_symbol_id
            fallback_name = None
            fallback_file = relation.from_file_path
        else:
            endpoint_id = relation.to_symbol_id
            fallback_name = relation.to_qualified_name or relation.to_name
            fallback_file = relation.to_file_path
        is_call = is_call_site(relation)
        key = (endpoint_id if endpoint_id is not None else f"~{fallback_name}", is_call)
        group = grouped.get(key)
        if group is None:
            group = _Group(
                endpoint_id=endpoint_id,
                endpoint_name=fallback_name,
                endpoint_file=fallback_file,
                sites=[],
                total_sites=0,
                is_call=is_call,
            )
            grouped[key] = group
        group.sites.append(relation)
        group.total_sites += 1
    groups = list(grouped.values())
    # one_hop sorts by evidence with a unique relation ID as the last key.
    # Filtering preserves site order and insertion order ranks each group's best site.
    if visible_last_line is not None:
        groups.sort(
            key=lambda group: any(
                (site.start_line or 0) <= visible_last_line for site in group.sites
            )
        )
    return groups


def _limit_incoming(groups: list[_Group], limit: int) -> list[_Group]:
    """Keep a test and a non-test caller when a tie at the cutoff permits it."""
    if len(groups) <= limit:
        return groups
    kept = groups[:limit]
    callers = [i for i, group in enumerate(kept) if group.is_call]
    if len(callers) < 2:
        return kept
    paths = {is_test_path(kept[i].sites[0].from_file_path) for i in callers}
    if len(paths) == 1:
        last = kept[callers[-1]].sites[0]
        for i in range(limit, len(groups)):
            group = groups[i]
            site = group.sites[0]
            if site.resolution != last.resolution or site.confidence != last.confidence:
                break
            if group.is_call and is_test_path(site.from_file_path) not in paths:
                kept[callers[-1]] = group
                break
    return kept


_GROUP_FIELDS = ("h", "n", "f", "l", "sites", "more")
_SITE_FIELDS = ("f", "l", "res", "conf", "use")
type _SiteRow = tuple[int, int | None, str | None, str, str | None]


def _site_entry(relation: Relation, files: FileTable) -> _SiteRow:
    return (
        files.index(relation.from_file_path),
        relation.start_line,
        relation.resolution,
        relation.confidence,
        relation.usage_kind,
    )


def _group_entry(group: _Group, files: FileTable) -> list[object]:
    endpoint = group.endpoint
    path = endpoint.file_path if endpoint is not None else group.endpoint_file
    kept = group.sites[:MAX_SITES_PER_GROUP]
    row: list[object] = [
        symbol_handle(endpoint.id) if endpoint is not None else None,
        endpoint.name if endpoint is not None else group.endpoint_name,
        files.index(path) if path is not None else None,
        endpoint.start_line if endpoint is not None else None,
        [_site_entry(site, files) for site in kept],
    ]
    if group.total_sites > len(kept):
        row.append(group.total_sites - len(kept))
    return row


def _src_truncated(item: _Selected) -> bool:
    """The definition outgrew the fixed slice cap.

    Reads ``SourceSlice.truncated``, which the verified head read sets when the body
    exceeded the initial source cap. Deliberately independent of ``src_max``: the budget
    lowering that bound is a different cause with its own field, and folding the two
    together reported an under-cap body as fixed-cap-truncated.
    """
    if item.src is None or item.src_dropped:
        return False
    return item.src.truncated


def _src_shortened(item: _Selected) -> bool:
    """The wire budget removed lines the fixed slice would otherwise have contained.

    Requires lines to be actually lost: a body shorter than the reduced bound loses
    nothing, so lowering ``src_max`` alone is not shortening.
    """
    if item.src is None or item.src_dropped:
        return False
    return item.src.end_line - item.src.start_line + 1 > item.src_max


def _extraction_entry(language: str, produced_evidence: bool) -> dict[str, object]:
    """Call and extraction calibration for one language.

    ``evidence: false`` marks a language that is indexed in this workspace but produced
    none of the returned relations — it is here so a zero-caller answer can be read
    against its call coverage. The key is omitted for evidence-producing languages, so
    the common payload is unchanged.
    """
    entry: dict[str, object] = {
        "language": language,
        "completeness": str(reference_extraction(language)),
        # Empty means this language proves no calls at all, so its usages are reported
        # entirely as neutral refs_in/refs_out.
        "call_kinds": list(call_usage_kinds(language)),
        "limitations": list(reference_limitations(language)),
    }
    if not produced_evidence:
        entry["evidence"] = False
    return entry


def _shown_source_end(start_line: int, text: str, max_lines: int) -> tuple[list[str], int]:
    """The lines actually shown under the current per-symbol cap, and their end line."""
    shown = text.split("\n")[:max_lines]
    return shown, start_line + len(shown) - 1


def _next_token(handle: str, symbol: Symbol, shown_end: int, content_hash: str) -> str | None:
    """Continuation for the first unshown line, or None at the stored span's end."""
    if shown_end >= symbol.end_line:
        return None
    start_line = shown_end + 1
    fingerprint = source_fingerprint(symbol, start_line, content_hash)
    return continuation_token(handle, start_line, fingerprint)


def _continuation_entry(item: _Continuation, files: FileTable) -> dict[str, object]:
    shown, end_line = _shown_source_end(item.start_line, item.src.text, item.src_max)
    more = item.src.truncated or end_line < item.src.end_line
    entry: dict[str, object] = {
        "h": item.handle,
        "f": files.index(item.symbol.file_path),
        "lines": [item.start_line, end_line],
        "more": more,
        "text": "\n".join(shown),
    }
    if more:
        token = _next_token(item.handle, item.symbol, end_line, item.content_hash)
        if token is not None:
            entry["next"] = token
            entry["remaining_lines"] = item.symbol.end_line - end_line
    return entry


def _kept_site_count(selected: _Selected) -> int:
    kept = 0
    for group_list in (
        selected.callers,
        selected.callees,
        selected.refs_in,
        selected.refs_out,
    ):
        for group in group_list:
            kept += min(len(group.sites), MAX_SITES_PER_GROUP)
    return kept


@dataclass(frozen=True, slots=True)
class _Evidence:
    """What the returned relations are made of, for honest coverage reporting."""

    selected: list[_Selected]
    missing: list[str]
    # Languages to calibrate, evidence-producing ones first. When a selected symbol has
    # no incoming relations this also carries the other workspace languages, because a
    # caller could have been written in any of them and the agent needs their call
    # coverage to read the zero honestly. `evidence` marks which is which.
    languages: list[str]
    evidence_languages: frozenset[str]
    languages_omitted: int
    continuations: list[_Continuation]
    # (token, reason) pairs; reasons: invalid, unknown-symbol, stale, out-of-range,
    # source-unavailable.
    rejected_continuations: list[tuple[str, str]]


def _build_selected(
    reads: ReadProjections,
    request_keys: tuple[str, ...],
    workspace_root: Path,
    focus: InspectFocus = "default",
    *,
    compact: bool = False,
) -> _Evidence:
    continuation_keys: list[str] = []
    for key in request_keys:
        if looks_like_continuation(key) and key not in continuation_keys:
            continuation_keys.append(key)
    plain_keys = [key for key in request_keys if not looks_like_continuation(key)]
    handles = [key for key in plain_keys if is_symbol_handle(key)]
    stable_ids = [key for key in plain_keys if not is_symbol_handle(key)]
    by_handle = reads.get_symbols_by_handles(handles) if handles else {}
    by_id = reads.get_symbols_by_ids(stable_ids) if stable_ids else {}
    resolved: dict[str, Symbol] = {}
    missing: list[str] = []
    for key in plain_keys:
        symbol = by_handle.get(key) if is_symbol_handle(key) else by_id.get(key)
        if symbol is None:
            if key not in missing:
                missing.append(key)
        elif symbol.id not in {s.id for s in resolved.values()}:
            resolved[key] = symbol

    selected_ids = [symbol.id for symbol in resolved.values()]
    hop = one_hop(reads, selected_ids)

    # A relation carries no language, so call evidence is judged against the language
    # the indexer recorded for the file the usage was written in. That file is
    # `from_file_path` in both directions: the selected symbol's own file for an
    # outgoing reference, the far endpoint's file for an incoming one.
    site_paths = {
        relation.from_file_path
        for symbol in resolved.values()
        for relation in (*hop.incoming.get(symbol.id, []), *hop.outgoing.get(symbol.id, []))
    }
    site_languages = reads.languages_by_path(sorted(site_paths))

    def _is_call_site(relation: Relation) -> bool:
        return is_call_usage(site_languages.get(relation.from_file_path), relation.usage_kind)

    parsed_by_key = {key: parse_continuation(key) for key in continuation_keys}
    continuation_handles = sorted(
        {parsed.handle for parsed in parsed_by_key.values() if parsed is not None}
    )
    continuation_symbols = (
        reads.get_symbols_by_handles(continuation_handles) if continuation_handles else {}
    )
    # Hashes are fetched before any disk read so the head slice can be verified
    # against the same stored hash the continuation path uses.
    hash_paths = {symbol.file_path for symbol in resolved.values()}
    hash_paths.update(symbol.file_path for symbol in continuation_symbols.values())
    content_hashes = reads.content_hashes_by_path(sorted(hash_paths)) if hash_paths else {}

    # A single anchor can use spare space beyond the ordinary per-section
    # limits. Batches retain the normal caps to bound assembly costs.
    single = len(request_keys) == 1
    incoming_limit = MAX_GROUPS_PER_DIRECTION * (
        2 if single and focus in ("callers", "impact") else 1
    )
    outgoing_limit = MAX_GROUPS_PER_DIRECTION * (2 if single and focus == "callees" else 1)
    selected: list[_Selected] = []
    endpoint_ids: set[str] = set()
    children_by_id: dict[str, list[str]] = {}
    kept_groups: list[_Group] = []
    for symbol in resolved.values():
        item = _Selected(symbol=symbol, handle=symbol_handle(symbol.id))
        if single and focus == "source":
            item.src_max *= 2
        if single and focus == "structure":
            item.children_cap *= 2
        if not compact and symbol.container_id is not None:
            endpoint_ids.add(symbol.container_id)
        incoming = hop.incoming.get(symbol.id, [])
        outgoing = hop.outgoing.get(symbol.id, [])
        in_references = [r for r in incoming if r.kind is RelationKind.REFERENCES]
        out_references = [r for r in outgoing if r.kind is RelationKind.REFERENCES]
        item.in_total = len(in_references)
        item.out_total = len(out_references)
        if not compact:
            children_by_id[symbol.id] = [
                r.to_symbol_id
                for r in outgoing
                if r.kind is RelationKind.CONTAINS and r.to_symbol_id is not None
            ]
            endpoint_ids.update(children_by_id[symbol.id])
        # Calls and neutral references share each direction's group limit.
        incoming_groups = _build_groups(
            in_references,
            endpoint_side="from",
            is_call_site=_is_call_site,
        )
        if focus == "callers":
            incoming_groups.sort(key=lambda group: not group.is_call)
        kept_incoming = _limit_incoming(incoming_groups, incoming_limit)
        item.callers = [group for group in kept_incoming if group.is_call]
        item.refs_in = [group for group in kept_incoming if not group.is_call]
        outgoing_groups = _build_groups(
            out_references,
            endpoint_side="to",
            is_call_site=_is_call_site,
            visible_last_line=symbol.start_line + item.src_max - 1,
        )
        if focus == "callees":
            outgoing_groups.sort(key=lambda group: not group.is_call)
        kept_outgoing = outgoing_groups[:outgoing_limit]
        item.callees = [group for group in kept_outgoing if group.is_call]
        item.refs_out = [group for group in kept_outgoing if not group.is_call]
        kept_groups.extend(kept_incoming)
        kept_groups.extend(kept_outgoing)
        item.content_hash = content_hashes.get(symbol.file_path, "")
        if item.content_hash:
            span = symbol.end_line - symbol.start_line + 1
            # Verify once. Reserve the ordinary head before spending spare space on a tail.
            finishable = (
                focus in ("default", "source") and item.src_max < span <= 2 * MAX_SOURCE_LINES
            )
            verified = read_verified_source_window(
                workspace_root,
                symbol,
                start_line=symbol.start_line,
                max_lines=span if finishable else item.src_max,
                content_hash=item.content_hash,
            )
            item.src = verified.slice
            item.src_stale = verified.stale
            if finishable and item.src is not None and item.src.end_line == symbol.end_line:
                item.full_source = item.src.text
                item.src = SourceSlice(
                    symbol.start_line,
                    symbol.start_line + item.src_max - 1,
                    "\n".join(item.src.text.split("\n", item.src_max)[: item.src_max]),
                    truncated=True,
                )
        # A symbol without a stored file hash cannot be verified; failing closed
        # (unavailable) beats serving bytes that may not match the stored span.
        item.src_missing = item.src is None and not item.src_stale
        item.hypotheses, item.hypotheses_total = reads.unresolved_references_by_name(
            symbol.name, limit=MAX_HYPOTHESES
        )
        selected.append(item)

    # The same use can also appear under another anchor or as a hypothesis.
    stale_paths = {item.symbol.file_path for item in selected if item.src_stale}
    if stale_paths:

        def without_stale_lines(sites: list[Relation]) -> list[Relation]:
            return [
                replace(site, start_line=None, start_byte_col=None)
                if site.from_file_path in stale_paths
                else site
                for site in sites
            ]

        for group in kept_groups:
            group.sites = without_stale_lines(group.sites[:MAX_SITES_PER_GROUP])
        for item in selected:
            item.hypotheses = without_stale_lines(item.hypotheses)

    if selected:
        # Group ranking uses site evidence alone. Fetch only retained endpoints.
        endpoint_ids.update(g.endpoint_id for g in kept_groups if g.endpoint_id is not None)
        endpoints = reads.get_symbols_by_ids(sorted(endpoint_ids)) if endpoint_ids else {}
        for group in kept_groups:
            if group.endpoint_id is not None:
                group.endpoint = endpoints.get(group.endpoint_id)
        if not compact:
            rosters = reads.top_level_symbols_by_paths(
                sorted({item.symbol.file_path for item in selected}),
                per_file_limit=MAX_SIBLINGS + 1,
                imports_last=focus == "structure",
            )
            for item in selected:
                if item.symbol.container_id is not None:
                    item.parent = endpoints.get(item.symbol.container_id)
                child_ids = children_by_id[item.symbol.id]
                item.children = [endpoints[cid] for cid in child_ids if cid in endpoints]
                item.children.sort(key=lambda child: (child.start_byte, child.name))
                item.children_total = len(item.children)
                roster, total = rosters.get(item.symbol.file_path, ([], 0))
                item.siblings = [s for s in roster if s.id != item.symbol.id][:MAX_SIBLINGS]
                top_level = item.symbol.container_id is None
                item.siblings_discovered = max(0, total - 1 if top_level else total)

    continuations: list[_Continuation] = []
    rejected: list[tuple[str, str]] = []
    for key in continuation_keys:
        parsed = parsed_by_key[key]
        if parsed is None:
            rejected.append((key, "invalid"))
            continue
        symbol = continuation_symbols.get(parsed.handle)
        if symbol is None:
            rejected.append((key, "unknown-symbol"))
            continue
        content_hash = content_hashes.get(symbol.file_path, "")
        if parsed.fingerprint != source_fingerprint(symbol, parsed.start_line, content_hash):
            rejected.append((key, "stale"))
            continue
        # The head slice always starts at the definition, so a valid continuation
        # begins strictly after it and inside the stored span.
        if not symbol.start_line < parsed.start_line <= symbol.end_line:
            rejected.append((key, "out-of-range"))
            continue
        verified = read_verified_source_window(
            workspace_root,
            symbol,
            start_line=parsed.start_line,
            max_lines=MAX_CONTINUATION_LINES,
            content_hash=content_hash,
        )
        if verified.stale:
            # The file changed on disk after indexing: serving this window would
            # splice a newer file version onto a head slice from the older one.
            rejected.append((key, "stale"))
            continue
        if verified.slice is None:
            rejected.append((key, "source-unavailable"))
            continue
        continuations.append(
            _Continuation(
                token=key,
                symbol=symbol,
                handle=parsed.handle,
                start_line=parsed.start_line,
                src=verified.slice,
                content_hash=content_hash,
            )
        )

    evidence_languages = {item.symbol.language for item in selected}
    evidence_languages.update(site_languages.values())
    ordered = sorted(evidence_languages)
    if any(item.in_total == 0 for item in selected):
        # A caller can be written in any indexed language, so a zero-incoming answer is
        # only readable against the call coverage of all of them. They are calibrated in
        # the same structure rather than named in a second one, so the agent never has a
        # language it was told to check but has no metadata for.
        ordered += [
            language
            for language in reads.workspace_languages()
            if language not in evidence_languages
        ]
    return _Evidence(
        selected=selected,
        missing=missing,
        languages=ordered[:MAX_EXTRACTION_LANGUAGES],
        evidence_languages=frozenset(evidence_languages),
        languages_omitted=max(0, len(ordered) - MAX_EXTRACTION_LANGUAGES),
        continuations=continuations,
        rejected_continuations=rejected,
    )


def _inspect_path(
    reads: ReadProjections,
    request: InspectRequest,
    root: Path,
    budget: int,
    workspace: "SemanticWorkspace | PathOwners | None" = None,
    *,
    scoped: bool = False,
) -> str:
    return inspect_call_path(
        reads,
        request.symbols[0],
        request.symbols[-1],
        budget,
        via_key=request.symbols[1] if len(request.symbols) == 3 else None,
        source_root=root if request.focus == "source" else None,
        workspace=workspace,
        scoped=scoped,
    )


def inspect_backend_path(
    index: SymbolIndex,
    request: InspectRequest,
    *,
    workspace_root: Path,
    workspace: "SemanticWorkspace",
) -> str:
    """Inspect one published generation. Reject a late result without structural fallback."""
    if request.mode != "path":
        raise ValueError("Backend path inspection requires path mode")
    budget = clamp(request.token_budget, INSPECT_MIN_TOKEN_BUDGET, PUBLIC_MAX_TOKEN_BUDGET)
    if workspace.root != workspace_root.resolve():
        return _missing_path("stale", budget)
    with index.read_session() as reads:
        return _inspect_path(reads, request, workspace_root, budget, workspace)


def inspect_backend_target(
    index: SymbolIndex,
    facts: Sequence[Evidence],
    *,
    workspace_root: Path,
    current: Callable[[], Snapshot | None],
    token_budget: int = INSPECT_DEFAULT_TOKEN_BUDGET,
) -> tuple[Binding, str | None]:
    """Inspect one provider location in a pinned read. Never expand trusted paths."""
    if not facts:
        return Binding(gap="unavailable"), None
    if len(facts) != 1:
        return Binding(gap="ambiguous"), None
    (fact,) = facts
    if fact.snapshot.root != workspace_root.resolve():
        return Binding(gap="stale"), None
    with index.read_session() as reads:
        binding = bind(reads, fact, current())
        reply = None
        if binding.handle is not None:
            request = InspectRequest((binding.handle,), focus="source")
            budget = clamp(token_budget, INSPECT_MIN_TOKEN_BUDGET, PUBLIC_MAX_TOKEN_BUDGET)
            reply = _inspect_in_session(reads, request, workspace_root, budget)
    if current() != fact.snapshot:
        return Binding(gap="stale"), None
    return binding, reply


def inspect_symbols(
    index: SymbolIndex,
    request: InspectRequest,
    *,
    workspace_root: Path,
    workspace: "SemanticWorkspace | PathOwners | None" = None,
    inline_java: "SemanticWorkspace | None" = None,
) -> str:
    """Inspect 1-8 selected symbols in one read snapshot.

    Returns definitions, bounded source slices, parents/children, grouped
    callers/callees/other references with stored resolution, confidence, and
    usage kind verbatim, unresolved hypotheses, and endpoint definitions, as a
    compact JSON string never exceeding ``token_budget * 4`` characters.
    """
    if not request.symbols or len(request.symbols) > MAX_SYMBOLS:
        msg = f"synapse_inspect accepts 1-{MAX_SYMBOLS} symbols, got {len(request.symbols)}"
        raise ValueError(msg)
    token_budget = clamp(request.token_budget, INSPECT_MIN_TOKEN_BUDGET, PUBLIC_MAX_TOKEN_BUDGET)

    with index.read_session() as reads:
        if any(key.startswith("u_") and "@" in key for key in request.symbols):
            if (
                len(request.symbols) != 1
                or request.mode != "default"
                or request.focus != "default"
                or request.line is not None
            ):
                raise ValueError("Pass one call site alone without options")
            if workspace is not None and workspace.root != workspace_root:
                workspace = None
            return inspect_site(reads, workspace, request.symbols[0])
        if request.mode == "di":
            return inspect_registrations(reads, workspace_root, request.symbols[0], token_budget)
        if request.mode == "path":
            if workspace is not None and (
                not workspace.path_languages or workspace.root != workspace_root.resolve()
            ):
                workspace = None
            return _inspect_path(
                reads, request, workspace_root, token_budget, workspace, scoped=True
            )
        if request.line is not None:
            args = reads, workspace_root, request.symbols[0], request.line, token_budget
            if request.mode == "snippet":
                return inspect_snippet(*args, column=request.column)
            return inspect_line_window(*args)
        if (
            (workspace is None and inline_java is None)
            or request.mode != "default"
            or request.focus != "default"
            or len(request.symbols) != 1
            or os.getenv("SYNAPSE_TRUSTED_WORKSPACE") != str(workspace_root)
        ):
            return _inspect_in_session(reads, request, workspace_root, token_budget)

        from synapse.core.watch import PathOwners

        if inline_java is not None:
            host = inline_java if workspace is None or workspace is inline_java else None
            language, provider = "java", "javac"
        else:
            host = (
                workspace.owners.get("csharp") if isinstance(workspace, PathOwners) else workspace
            )
            language, provider = "csharp", "Roslyn"
        if (
            host is None
            or host.root != workspace_root
            or host.path_languages != (language,)
            or (inline_java is None and host.provider != provider)
        ):
            return _inspect_in_session(reads, request, workspace_root, token_budget)
        batch = host.calls() if inline_java is not None else host.peek_calls()
        raw = _inspect_in_session(
            reads,
            request,
            workspace_root,
            token_budget,
            reserve_inline=inline_java is not None and batch is not None,
        )
        if (
            batch is None
            or batch.snapshot.root != workspace_root
            or batch.snapshot.provider != provider
        ):
            return raw
        try:
            render = inline_java_calls if inline_java is not None else published_call
            staged = render(reads, raw, batch)
        except (OSError, ValueError, sqlite3.Error):
            return raw
    if not staged:
        return raw
    current = (
        host.current() == batch.snapshot if inline_java is not None else host.confirm_calls(batch)
    )
    if current and os.getenv("SYNAPSE_TRUSTED_WORKSPACE") == str(workspace_root):
        return staged
    return raw


def _sibling_entry(peer: Symbol) -> dict[str, object]:
    return {"h": symbol_handle(peer.id), "n": peer.name, "l": peer.start_line}


def _sibling_savings_bound(item: _Selected, _payload: dict[str, object]) -> int:
    # Even the last row can remove at most its wrapper. Omission counters only grow.
    return len(serialize({"siblings": [_sibling_entry(item.siblings[-1])]}))


def _relation_savings_bound(row: Relation | _Group, payload: dict[str, object]) -> int | None:
    # Removing a path can renumber every file index. Single-digit indexes keep their width.
    paths = payload["files"]
    if not isinstance(paths, list) or len(paths) > 10:
        return None
    files = FileTable()
    if isinstance(row, _Group):
        # A neutral group always remains. The wrapper covers a digit lost from relations_returned.
        removed: dict[str, object] = {"refs_out": [_group_entry(row, files)]}
    else:
        # The last hypothesis can also remove the shared site legend.
        removed = {"hypotheses": [_site_entry(row, files)], "site_fields": _SITE_FIELDS}
    return len(serialize({**removed, "files": files.paths()}))


def _inspect_in_session(
    reads: ReadProjections,
    request: InspectRequest,
    workspace_root: Path,
    token_budget: int,
    *,
    reserve_inline: bool = False,
) -> str:
    pending = reads.get_meta(PENDING_REFRESH_KEY) is not None
    compact = request.mode == "compact"
    scope = "compact-one-hop" if compact else "selected-symbol-one-hop"
    evidence = _build_selected(
        reads, request.symbols, workspace_root, request.focus, compact=compact
    )
    selected = evidence.selected
    missing = evidence.missing
    hint = handle_hint(missing)
    continuations = evidence.continuations
    rejected_continuations = evidence.rejected_continuations
    continuation_requested = len(continuations) + len(rejected_continuations)

    def _symbol_entry(item: _Selected, files: FileTable) -> dict[str, object]:
        symbol = item.symbol
        entry: dict[str, object] = {
            "h": item.handle,
            "n": symbol.qualified_name or symbol.name,
            "k": str(symbol.kind),
            "f": files.index(symbol.file_path),
            "lines": [symbol.start_line, symbol.end_line],
        }
        if symbol.signature is not None:
            entry["sig"] = symbol.signature
        if item.parent is not None:
            entry["parent"] = {
                "h": symbol_handle(item.parent.id),
                "n": item.parent.name,
                "k": str(item.parent.kind),
            }
        if item.children:
            kept_children = item.children[: item.children_cap]
            entry["children"] = [symbol_ref(child, files) for child in kept_children]
            entry["children_total"] = item.children_total
        if item.siblings:
            entry["siblings"] = [_sibling_entry(s) for s in item.siblings]
        if item.siblings_discovered > len(item.siblings):
            entry["siblings_omitted"] = item.siblings_discovered - len(item.siblings)
        if item.src is not None and not item.src_dropped:
            end_line = min(item.src.end_line, item.src.start_line + item.src_max - 1)
            lines = item.src.text.split("\n")[: item.src_max]
            src: dict[str, object] = {
                "lines": [item.src.start_line, end_line],
                # Entry-level meaning: the text shown here is incomplete, whatever the
                # cause. Coverage names the causes separately; `shortened` below marks
                # the budget as one of them.
                "truncated": _src_truncated(item) or _src_shortened(item),
                "text": "\n".join(lines),
            }
            if _src_shortened(item):
                src["shortened"] = True
            if src["truncated"]:
                token = _next_token(item.handle, symbol, end_line, item.content_hash)
                if token is not None:
                    src["next"] = token
                    # Cost hint, derived from the same returned end as the token so
                    # the two can never disagree. Present exactly when `next` is.
                    src["remaining_lines"] = symbol.end_line - end_line
            entry["src"] = src
        elif item.src_stale:
            # The file changed on disk after indexing; the stored span cannot be
            # served without presenting post-index bytes as indexed evidence.
            entry["src_stale"] = True
        elif item.src_missing:
            entry["src_unavailable"] = True
        if (item.src_stale or item.src_missing) and (item.callees or item.refs_out):
            entry["out_sites_index_only"] = True
        if item.callers:
            entry["callers"] = [_group_entry(group, files) for group in item.callers]
        if item.callees:
            entry["callees"] = [_group_entry(group, files) for group in item.callees]
        if item.refs_in:
            entry["refs_in"] = [_group_entry(group, files) for group in item.refs_in]
        if item.refs_out:
            entry["refs_out"] = [_group_entry(group, files) for group in item.refs_out]
        entry["in_total"] = item.in_total
        in_omitted = item.in_total - sum(
            min(len(g.sites), MAX_SITES_PER_GROUP) for g in (*item.callers, *item.refs_in)
        )
        if in_omitted > 0:
            entry["in_omitted"] = in_omitted
        entry["out_total"] = item.out_total
        out_omitted = item.out_total - sum(
            min(len(g.sites), MAX_SITES_PER_GROUP) for g in (*item.callees, *item.refs_out)
        )
        if out_omitted > 0:
            entry["out_omitted"] = out_omitted
        if item.hypotheses:
            entry["hypotheses"] = [_site_entry(relation, files) for relation in item.hypotheses]
        if item.hypotheses_total > len(item.hypotheses):
            entry["hyp_total"] = item.hypotheses_total
        return entry

    # Keep the accepted projection so final wire changes do not reparse its JSON.
    assembled: dict[str, object] | None = None

    def assemble(meta: dict[str, object]) -> dict[str, object]:
        nonlocal assembled
        files = FileTable()
        active = [item for item in selected if not item.dropped]
        symbol_entries = [_symbol_entry(item, files) for item in active]
        continuation_entries = [
            _continuation_entry(item, files) for item in continuations if not item.dropped
        ]
        relations_returned = sum(_kept_site_count(item) for item in active)
        hypotheses_returned = sum(len(item.hypotheses) for item in active)
        payload: dict[str, object] = {"files": files.paths()}
        if relations_returned:
            payload["group_fields"] = _GROUP_FIELDS
        if relations_returned or hypotheses_returned:
            payload["site_fields"] = _SITE_FIELDS
        payload["symbols"] = symbol_entries
        if continuation_entries:
            payload["continuations"] = continuation_entries
        if missing:
            payload["missing"] = list(missing)
            payload.update(hint)
        if rejected_continuations:
            payload["continuation_rejected"] = [
                {"token": token, "reason": reason} for token, reason in rejected_continuations
            ]
        relations_total = sum(item.in_total + item.out_total for item in selected)
        hypotheses_total = sum(item.hypotheses_total for item in active)
        coverage: dict[str, object] = {
            "scope": scope,
            "selected": len(active),
            "requested": len(request.symbols),
            "resolution_model": "syntactic-structural",
            # Reference extraction is per-language partial by construction; a returned
            # set is never proof that no further evidence exists.
            "exhaustive": False,
            "relations_returned": relations_returned,
            "relations_omitted": max(0, relations_total - relations_returned),
        }
        if pending:
            coverage["relations_index_only"] = "pending"
        if hypotheses_total:
            coverage["hypotheses_total"] = hypotheses_total
            coverage["hypotheses_omitted"] = max(0, hypotheses_total - hypotheses_returned)
        if continuation_requested:
            coverage["continuation_requested"] = continuation_requested
            continuation_omitted = sum(1 for item in continuations if item.dropped)
            if continuation_omitted:
                coverage["continuation_omitted"] = continuation_omitted
        for key, handles in (
            ("source_truncated", [i.handle for i in active if _src_truncated(i)]),
            ("source_shortened", [i.handle for i in active if _src_shortened(i)]),
            ("source_omitted", [i.handle for i in active if i.src_dropped]),
            ("source_stale", [i.handle for i in active if i.src_stale]),
            ("source_unavailable", [i.handle for i in active if i.src_missing]),
        ):
            if handles:
                coverage[key] = handles
        if evidence.languages:
            coverage["extraction"] = [
                _extraction_entry(language, language in evidence.evidence_languages)
                for language in evidence.languages
            ]
        if evidence.languages_omitted:
            coverage["extraction_omitted"] = evidence.languages_omitted
        payload["coverage"] = coverage
        payload["payload_complete"] = bool(meta.get("complete"))
        payload["budget"] = meta
        assembled = payload
        return payload

    def minimal(meta: dict[str, object]) -> dict[str, object]:
        nonlocal assembled
        assembled = None
        files = FileTable()
        entries: list[dict[str, object]] = [
            {
                "h": item.handle,
                "n": item.symbol.qualified_name or item.symbol.name,
                "f": files.index(item.symbol.file_path),
                "lines": [item.symbol.start_line, item.symbol.end_line],
            }
            for item in selected
        ]
        minimal_coverage: dict[str, object] = {
            "scope": scope,
            "requested": len(request.symbols),
        }
        if pending:
            minimal_coverage["relations_index_only"] = "pending"
        if continuation_requested:
            minimal_coverage["continuation_requested"] = continuation_requested
            minimal_coverage["continuation_omitted"] = len(continuations)
        payload: dict[str, object] = {
            "files": files.paths(),
            "symbols": entries,
            "coverage": minimal_coverage,
            "payload_complete": False,
            "budget": meta,
        }
        if missing:
            payload["missing"] = list(missing)
            payload.update(hint)
        return payload

    steps = _drop_steps(selected, continuations, request.focus)
    baseline = enforce_budget(
        assemble, steps, minimal, token_budget=token_budget, shrink_key="symbols"
    )
    result = baseline
    if not compact:
        result = _add_class_peers(reads, selected, baseline, token_budget, assembled)
        if request.share_siblings and len(selected) > 1 and assembled is not None:
            result = _share_siblings(assembled, result)
    if (
        reserve_inline
        or assembled is None
        or not any(item.full_source is not None for item in selected)
    ):
        return result
    return _finish_sources(selected, assembled, result, token_budget)


def _finish_sources(
    selected: list[_Selected], payload: dict[str, object], result: str, token_budget: int
) -> str:
    """Complete the cheapest tails first without displacing any existing evidence."""
    coverage, entries, budget = payload["coverage"], payload["symbols"], payload["budget"]
    assert isinstance(coverage, dict) and isinstance(entries, list) and isinstance(budget, dict)
    pending = coverage.get("source_truncated", [])
    cap = token_budget * CHARS_PER_TOKEN
    full = {item.handle: item.full_source for item in selected}
    candidates = []
    for entry in entries:
        src = entry.get("src")
        text = full.get(entry["h"])
        if text is None or len(text) > cap or not src or "next" not in src or src.get("shortened"):
            continue
        complete = {"lines": entry["lines"], "truncated": False, "text": text}
        candidates.append((len(serialize(complete)) - len(serialize(src)), entry, complete))

    for _, entry, complete in sorted(candidates, key=lambda row: row[0]):
        remaining = [h for h in pending if h != entry["h"]]
        if remaining:
            coverage["source_truncated"] = remaining
        else:
            del coverage["source_truncated"]
        entry["src"] = complete
        budget["estimated_tokens"] = estimate_tokens_for_chars(len(serialize(payload)))
        candidate = serialize(payload)
        if len(candidate) > cap:
            break
        result = candidate
        pending = remaining
    return result


def _share_siblings(payload: dict[str, object], result: str) -> str:
    """Reference only identical surviving lists, after all evidence selection."""
    entries = payload["symbols"]
    budget = payload["budget"]
    assert isinstance(entries, list) and isinstance(budget, dict)
    saved = 0
    for i, entry in enumerate(entries):
        if not (siblings := entry.get("siblings")):
            continue
        for owner in range(i):
            earlier = entries[owner]
            if earlier["f"] == entry["f"] and earlier.get("siblings") == siblings:
                ref = {"from": owner}
                saved += len(serialize({"siblings": siblings})) - len(serialize({"siblings": ref}))
                entry["siblings"] = ref
                break
    if not saved:
        return result
    size = len(result) - saved
    estimate = estimate_tokens_for_chars(size)
    size += len(str(estimate)) - len(str(budget["estimated_tokens"]))
    budget["estimated_tokens"] = estimate_tokens_for_chars(size)
    packed = serialize(payload)
    return packed if len(packed) < len(result) else result


def _add_class_peers(
    reads: ReadProjections,
    selected: list[_Selected],
    baseline: str,
    token_budget: int,
    payload: dict[str, object] | None = None,
) -> str:
    """Append bounded class methods without changing the baseline projection."""
    size = len(baseline)
    cap = token_budget * CHARS_PER_TOKEN
    if size + 40 > cap or not any(
        item.symbol.kind is SymbolKind.METHOD
        and item.parent is not None
        and item.parent.kind is SymbolKind.CLASS
        for item in selected
    ):
        return baseline
    if payload is None:
        payload = json.loads(baseline)
        assert payload is not None
    entries = payload.get("symbols", [])
    budget = payload.get("budget")
    if not isinstance(entries, list) or not isinstance(budget, dict):
        return baseline

    def handles(value: object) -> set[str]:
        if isinstance(value, dict):
            result = {value["h"]} if isinstance(value.get("h"), str) else set()
            for key, child in value.items():
                if key in ("callers", "callees", "refs_in", "refs_out"):
                    result.update(row[0] for row in child if row[0] is not None)
                else:
                    result.update(handles(child))
            return result
        if isinstance(value, list):
            list_result: set[str] = set()
            for child in value:
                list_result.update(handles(child))
            return list_result
        return set()

    exposed = handles(payload)
    by_handle = {item.handle: item for item in selected}
    queues: list[tuple[dict[str, object], int, list[tuple[str, str, int]]]] = []
    for entry in entries:
        item = by_handle.get(entry.get("h"))
        if (
            item is None
            or item.symbol.kind is not SymbolKind.METHOD
            or item.parent is None
            or item.parent.kind is not SymbolKind.CLASS
        ):
            continue
        candidates, total = reads.class_method_peers(item.symbol, limit=128)
        queues.append((entry, total, candidates))

    changed = False
    counts = [0] * len(queues)
    while sum(counts) < 6:
        advanced = False
        for index, (entry, total, candidates) in enumerate(queues):
            if counts[index] >= 3 or sum(counts) >= 6:
                continue
            while candidates:
                handle, name, line = candidates.pop(0)
                if handle in exposed:
                    continue
                peer = {"h": handle, "n": name, "l": line}
                # Compact JSON adds a comma per extra peer. The first replaces braces
                # with a single comma when its two fields join the existing entry.
                if "class_peers" in entry:
                    added = len(serialize(peer)) + 1
                else:
                    added = len(serialize({"class_peers": [peer], "class_peers_total": total})) - 1
                estimate = estimate_tokens_for_chars(size + added)
                new_size = size + added + len(str(estimate)) - len(str(budget["estimated_tokens"]))
                if new_size > cap:
                    continue
                peers = entry.setdefault("class_peers", [])
                assert isinstance(peers, list)
                peers.append(peer)
                entry["class_peers_total"] = total
                budget["estimated_tokens"] = estimate
                size = new_size
                exposed.add(handle)
                counts[index] += 1
                changed = advanced = True
                break
        if not advanced:
            break
    if not changed:
        return baseline
    final = serialize(payload)
    if len(final) > cap:
        # Keep the projection used by sibling sharing in sync with the fallback.
        payload.update(json.loads(baseline))
        return baseline
    return final


def _pop_sibling(item: _Selected) -> bool:
    if not item.siblings:
        return False
    item.siblings.pop()
    return True


def _pop_hypothesis(item: _Selected) -> bool:
    if item.hypotheses:
        item.hypotheses.pop()
        return True
    return False


def _pop_ref_out_group(item: _Selected) -> bool:
    if len(item.refs_out) > FLOOR_REF_GROUPS:
        item.refs_out.pop()
        return True
    return False


def _pop_ref_in_group(item: _Selected) -> bool:
    if len(item.refs_in) > FLOOR_REF_GROUPS:
        item.refs_in.pop()
        return True
    return False


def _pop_callee_group(item: _Selected, floor: int) -> bool:
    if len(item.callees) > floor:
        item.callees.pop()
        return True
    return False


def _pop_caller_group(item: _Selected, floor: int) -> bool:
    if len(item.callers) > floor:
        item.callers = _limit_incoming(item.callers, len(item.callers) - 1)
        return True
    return False


def _shrink_children(item: _Selected) -> bool:
    if item.children_cap > REDUCED_CHILDREN and len(item.children) > REDUCED_CHILDREN:
        item.children_cap = REDUCED_CHILDREN
        return True
    return False


def _halve_source(item: _Selected) -> bool:
    if item.src is None or item.src_dropped or item.src_max <= 10:
        return False
    item.src_max //= 2
    return True


def _drop_source(item: _Selected) -> bool:
    if item.src is None or item.src_dropped:
        return False
    item.src_dropped = True
    return True


def _drop_symbol(item: _Selected) -> bool:
    if item.dropped:
        return False
    item.dropped = True
    return True


def _halve_continuation(item: _Continuation) -> bool:
    if item.dropped or item.src_max <= CONTINUATION_FLOOR_LINES:
        return False
    item.src_max = max(CONTINUATION_FLOOR_LINES, item.src_max // 2)
    return True


def _continuation_halving_steps() -> int:
    """How many halvings reach the floor from the ceiling — never assume a count."""
    steps = 0
    size = MAX_CONTINUATION_LINES
    while size > CONTINUATION_FLOOR_LINES:
        size = max(CONTINUATION_FLOOR_LINES, size // 2)
        steps += 1
    return steps


def _drop_continuation(item: _Continuation) -> bool:
    if item.dropped:
        return False
    item.dropped = True
    return True


def _drop_steps(
    selected: list[_Selected], continuations: list[_Continuation], focus: InspectFocus
) -> list[DropStep]:
    """Deterministic degradation order; earlier-requested symbols degrade last.

    By default, selected-symbol source outranks redundant relation groups: hypotheses and excess
    neutral references drop first, then source halves, then caller/callee groups shrink
    to `REDUCED_GROUPS` and further to the `FLOOR_CALL_GROUPS` navigation set before any
    selected source is removed. Whole-source drops stay last so a pathological request
    near the symbol maximum still degrades honestly instead of exceeding the cap.

    Continuation windows are the explicit ask of their request, so they halve only
    after every full symbol's source has halved, and a whole continuation drops only
    after whole sources — the agent still holds the token and loses no position,
    while a dropped source has no recovery path inside the surface.
    """
    steps: list[DropStep] = []
    reverse = list(reversed(selected))
    reverse_continuations = list(reversed(continuations))

    def _step(
        category: str,
        item: _Selected,
        apply: Callable[[_Selected], bool],
        row: Relation | _Group | None = None,
    ) -> DropStep:
        bound = partial(_relation_savings_bound, row) if row is not None else None
        return DropStep(category, partial(apply, item), bound)

    for item in reverse:
        for hypothesis in reversed(item.hypotheses):
            steps.append(_step("hypothesis", item, _pop_hypothesis, hypothesis))
    # Siblings are parser-proven facts but carry no reference evidence: a pure
    # discoverability affordance recoverable by one follow-up call, so they yield
    # before any stored provenance about the inspected symbol.
    for item in reverse:
        pop = partial(_pop_sibling, item)
        bound = partial(_sibling_savings_bound, item)
        for peer in reversed(item.siblings):
            category = "sibling"
            if focus == "structure" and peer.kind == SymbolKind.IMPORT:
                category = "import"
            steps.append(DropStep(category, pop, bound))
    for item in reverse:
        for group in reversed(item.refs_out[FLOOR_REF_GROUPS:]):
            steps.append(_step("ref-group", item, _pop_ref_out_group, group))
    for item in reverse:
        for group in reversed(item.refs_in[FLOOR_REF_GROUPS:]):
            category = "ref-in-group" if focus == "impact" else "ref-group"
            steps.append(_step(category, item, _pop_ref_in_group, group))
    for item in reverse:
        steps.append(_step("children", item, _shrink_children))
    for item in reverse:
        if item.src_max > MAX_SOURCE_LINES:
            steps.append(_step("source", item, _halve_source))
        steps.append(_step("source", item, _halve_source))
        steps.append(_step("source", item, _halve_source))
    for cont in reverse_continuations:
        for _ in range(_continuation_halving_steps()):
            steps.append(DropStep("continuation", partial(_halve_continuation, cont)))
    for item in reverse:
        for _ in range(max(0, len(item.callees) - REDUCED_GROUPS)):
            steps.append(
                _step("callee-group", item, partial(_pop_callee_group, floor=REDUCED_GROUPS))
            )
    for item in reverse:
        for _ in range(max(0, len(item.callers) - REDUCED_GROUPS)):
            steps.append(
                _step("caller-group", item, partial(_pop_caller_group, floor=REDUCED_GROUPS))
            )
    for item in reverse:
        for _ in range(max(0, min(len(item.callees), REDUCED_GROUPS) - FLOOR_CALL_GROUPS)):
            steps.append(
                _step("callee-group", item, partial(_pop_callee_group, floor=FLOOR_CALL_GROUPS))
            )
    for item in reverse:
        for _ in range(max(0, min(len(item.callers), REDUCED_GROUPS) - FLOOR_CALL_GROUPS)):
            steps.append(
                _step("caller-group", item, partial(_pop_caller_group, floor=FLOOR_CALL_GROUPS))
            )
    if focus != "default":
        protected = _PROTECTED[focus]
        steps.sort(key=lambda step: step.category in protected)
    for item in reverse:
        steps.append(_step("source", item, _drop_source))
    for cont in reverse_continuations:
        steps.append(DropStep("continuation", partial(_drop_continuation, cont)))
    for item in reverse[:-1]:
        steps.append(_step("symbol", item, _drop_symbol))
    return steps
