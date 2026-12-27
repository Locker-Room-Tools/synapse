"""Read fixed JVM calls from published javac or kotlinc evidence."""

import json
import os
from collections import Counter
from typing import TYPE_CHECKING, Literal

from synapse.core.index import (
    ReadProjections,
    SymbolIndex,
    hash_source,
    is_symbol_handle,
    read_verified_source_window,
    symbol_handle,
)
from synapse.core.models import SymbolKind
from synapse.core.navigation.budget import estimate_tokens, serialize
from synapse.core.navigation.render import render_definition
from synapse.core.semantics import CallBatch, Evidence, Snapshot, bind

if TYPE_CHECKING:
    from synapse.core.watch import SemanticWorkspace


_TARGET_BYTES = 1024


def _gap(reason: str) -> str:
    return serialize({"gap": reason})


def inspect_java_use(
    index: SymbolIndex, host: "SemanticWorkspace", caller: str, line: int, column: int
) -> str:
    """Read the approved monitor's current fixed call without scheduling analysis."""
    return _inspect_use(index, host, caller, line, column, "javac")


def inspect_kotlin_use(
    index: SymbolIndex, host: "SemanticWorkspace", caller: str, line: int, column: int
) -> str:
    """Resolve a saved top-level Kotlin call from the current source set."""
    return _inspect_use(index, host, caller, line, column, "kotlinc")


def _inspect_use(
    index: SymbolIndex,
    host: "SemanticWorkspace",
    caller: str,
    line: int,
    column: int,
    provider: Literal["javac", "kotlinc"],
) -> str:
    kotlin = provider == "kotlinc"
    if os.getenv("SYNAPSE_TRUSTED_WORKSPACE") != str(host.root):
        item: dict[str, object] = {"gap": "untrusted"}
    elif (snapshot := host.current()) is None:
        item = {"gap": host.failure_reason}
    else:
        item = json.loads(
            _inspect_jvm_target(
                index, host, snapshot, caller, line, column, provider, kotlin_target=kotlin
            )
        )
        if "gap" not in item:
            item.update(provider=provider, role="call")
    return render_definition(item, "saved-kotlin-definition" if kotlin else "saved-java-definition")


def inspect_java_call_target(
    index: SymbolIndex,
    host: "SemanticWorkspace",
    request: Snapshot,
    caller: str,
    line: int,
    column: int,
) -> str:
    """Resolve a fixed invocation in a method at its name's first byte.

    Supply the trusted workspace's index, live javac host, captured snapshot,
    caller handle and one-based file line and UTF-8 byte column. Return JSON
    with h, file, line, source and truncated, or only gap. Never start analysis.
    """
    return _inspect_jvm_target(index, host, request, caller, line, column, "javac")


def inspect_kotlin_java_call_target(
    index: SymbolIndex,
    host: "SemanticWorkspace",
    request: Snapshot,
    caller: str,
    line: int,
    column: int,
) -> str:
    """Resolve a fixed Java call in a top-level Kotlin function.

    Supply the trusted workspace's index, live kotlinc host, captured snapshot,
    caller handle and one-based file line and UTF-8 byte column of the name.
    Return JSON with h, file, line, source and truncated, or only gap.
    """
    return _inspect_jvm_target(index, host, request, caller, line, column, "kotlinc")


def _inspect_jvm_target(
    index: SymbolIndex,
    host: "SemanticWorkspace",
    request: Snapshot,
    caller: str,
    line: int,
    column: int,
    provider: Literal["javac", "kotlinc"],
    *,
    kotlin_target: bool = False,
) -> str:
    root = host.root
    if os.getenv("SYNAPSE_TRUSTED_WORKSPACE") != str(root):
        return _gap("untrusted")
    if request.root != root or request.provider != provider or host.current() != request:
        return _gap("stale")
    if type(line) is not int or line < 1:
        return _gap("outside-caller")
    if type(column) is not int or column < 1:
        return _gap("bad-column")
    with index.read_session() as reads:
        if is_symbol_handle(caller):
            owner = reads.get_symbols_by_handles([caller]).get(caller)
        else:
            owner = reads.get_symbols_by_ids([caller]).get(caller)
            if owner:
                caller = symbol_handle(owner.id)
        if not owner:
            return _gap("unknown-caller")
        if provider == "javac":
            if owner.language != "java" or owner.kind != SymbolKind.METHOD:
                return _gap("unsupported-site")
        elif (
            owner.language != "kotlin"
            or owner.kind != SymbolKind.FUNCTION
            or owner.container_id is not None
        ):
            return _gap("unsupported-site")
        file = owner.file_path
        hashes = dict(request.hashes)
        if file not in hashes:
            return _gap("outside-build")
        if not owner.start_line <= line <= owner.end_line:
            return _gap("outside-caller")
        try:
            raw = (root / file).read_bytes()
        except OSError:
            return _gap("unavailable")
        if hash_source(raw) != hashes[file]:
            return _gap("stale")
        lines = raw.split(b"\n", line)
        if line > len(lines) or column > len(lines[line - 1]):
            return _gap("bad-column")
        offset = sum(len(s) + 1 for s in lines[: line - 1]) + column - 1
        if not owner.start_byte <= offset < owner.end_byte:
            return _gap("outside-caller")
        facts = host.at(file, offset)
        if not facts:
            return _gap("stale" if host.current() != request else "no-evidence")
        if len(facts) != 1:
            return _gap("ambiguous")
        (fact,) = facts
        if fact.snapshot != request:
            return _gap("stale")
        if fact.role != "call" or (fact.site.file, fact.site.start) != (file, offset):
            return _gap("unsupported-site")
        hit = _bound_target(
            reads, fact, request, caller, line, column, max_lines=5, kotlin_target=kotlin_target
        )
        if isinstance(hit, str):
            return hit
        result = serialize(hit)
    if host.current() != request:
        return _gap("stale")
    if os.getenv("SYNAPSE_TRUSTED_WORKSPACE") != str(root):
        return _gap("untrusted")
    return result if len(result.encode()) <= _TARGET_BYTES else _gap("budget")


def _bound_target(
    reads: ReadProjections,
    fact: Evidence,
    request: Snapshot,
    caller: str,
    line: int,
    column: int,
    *,
    max_lines: int,
    kotlin_target: bool = False,
) -> dict[str, object] | str:
    file = fact.site.file
    bound = bind(reads, fact, request)
    if bound.gap or not bound.handle:
        return _gap(bound.gap or "unavailable")
    if bound.owner_handle != caller:
        return _gap("owner-conflict")
    if not bound.call_site:
        return _gap(
            "owner-conflict" if reads.reference_at(file, line, column) else "unindexed-site"
        )
    target = reads.get_symbols_by_handles([bound.handle]).get(bound.handle)
    if not target:
        return _gap("unsupported-site")
    if kotlin_target:
        if (
            target.language != "kotlin"
            or target.kind != SymbolKind.FUNCTION
            or target.container_id is not None
        ):
            return _gap("unsupported-site")
    elif target.language != "java" or target.kind != SymbolKind.METHOD:
        return _gap("unsupported-site")
    window = read_verified_source_window(
        request.root,
        target,
        start_line=target.start_line,
        max_lines=max_lines,
        content_hash=dict(request.hashes)[target.file_path],
    )
    if not window.slice:
        return _gap("stale" if window.stale else "unavailable")
    src = window.slice
    return dict(
        h=bound.handle,
        file=target.file_path,
        line=src.start_line,
        source=src.text,
        truncated=src.truncated,
    )


def inline_java_calls(reads: ReadProjections, raw: str, batch: CallBatch) -> str | None:
    """Stage both targets from one publication. The caller must recheck it after the read."""
    page = json.loads(raw)
    if len(page.get("symbols", ())) != 1:
        return None
    entry = page["symbols"][0]
    src = entry.get("src")
    if not src or not src.get("text") or src["truncated"] or entry.get("out_omitted"):
        return None
    first, last = src["lines"]
    sites = [
        (group[0], group[1], site[1], site[2])
        for group in entry.get("refs_out", ())
        for site in group[4]
    ]
    counts = Counter(
        n
        for h, _, n, res in sites
        if h is None and res == "ambiguous" and n is not None and first <= n <= last
    )
    lines = [n for n, count in counts.items() if count == 2]
    if len(lines) != 1:
        return None
    line = lines[0]
    visible = Counter((h, name, res) for h, name, n, res in sites if n == line)
    if visible.total() not in (2, 3):
        return None
    caller = entry["h"]
    owner = reads.get_symbols_by_handles([caller]).get(caller)
    if not owner or owner.language != "java" or owner.kind != SymbolKind.METHOD:
        return None
    snap = batch.snapshot
    digest = dict(snap.hashes).get(owner.file_path)
    if not digest:
        return None
    data = (snap.root / owner.file_path).read_bytes()
    if hash_source(data) != digest:
        return None
    parts = data.split(b"\n", line)
    if line > len(parts):
        return None
    start = sum(len(part) + 1 for part in parts[: line - 1])
    end = start + len(parts[line - 1])
    facts = sorted(
        (f for f in batch.candidates(owner, False, 32) or () if start <= f.site.start < end),
        key=lambda f: f.site.start,
    )
    if len(facts) != visible.total() or len({f.site.start for f in facts}) != len(facts):
        return None
    calls = []
    for fact in facts:
        if fact.role != "call" or fact.site.file != owner.file_path:
            return None
        column = fact.site.start - start + 1
        row = reads.reference_at(owner.file_path, line, column)
        if not row or row.from_symbol_id != owner.id or row.to_name != fact.symbol:
            return None
        handle = symbol_handle(row.to_symbol_id) if row.to_symbol_id else None
        key = (handle, fact.symbol, row.resolution)
        if not visible[key]:
            return None
        visible[key] -= 1
        if handle and row.resolution in ("exact", "scoped", "unique-name"):
            # A resolved neighbour may be left out only when javac agrees at that byte.
            bound = bind(reads, fact, snap)
            if (
                bound.gap
                or bound.owner_handle != caller
                or bound.handle != handle
                or not bound.call_site
                or bound.call_site.id != row.id
            ):
                return None
            continue
        if handle or row.resolution != "ambiguous":
            return None
        hit = _bound_target(reads, fact, snap, caller, line, column, max_lines=12)
        if isinstance(hit, str) or len(serialize(hit).encode()) > _TARGET_BYTES:
            return None
        calls.append(dict(use=[line, column], **hit))
    page["javac_calls"] = calls
    budget = page["budget"]
    result = serialize(page)
    while budget["estimated_tokens"] != estimate_tokens(result):
        budget["estimated_tokens"] = estimate_tokens(result)
        result = serialize(page)
    if estimate_tokens(result) > budget["budget_tokens"]:
        return None
    return result
