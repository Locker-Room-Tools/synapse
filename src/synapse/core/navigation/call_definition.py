"""Resolve saved calls from published compiler evidence."""

import asyncio
import json
import re
from collections import Counter
from contextlib import nullcontext
from threading import Event
from typing import TYPE_CHECKING

from synapse.core.index import (
    ReadProjections,
    SymbolIndex,
    hash_source,
    is_symbol_handle,
    read_verified_source_window,
    symbol_handle,
)
from synapse.core.models import Symbol, SymbolKind
from synapse.core.navigation.budget import fit_enrichment, serialize
from synapse.core.navigation.render import render_definition
from synapse.core.semantics import CallBatch, Evidence, Snapshot, TypeScriptCalls, bind
from synapse.core.trust import is_trusted

if TYPE_CHECKING:
    from synapse.core.watch import PathOwners, SemanticWorkspace


_TARGET_BYTES = 1024


def _gap(reason: str) -> str:
    return serialize({"gap": reason})


_LANGUAGES = {
    "javac": ("java",),
    "kotlinc": ("kotlin",),
    "jvm-bytecode": ("kotlin", "java"),
    "go/packages": ("go",),
    "TypeScript": TypeScriptCalls.LANGUAGES,
    "Pyright": ("python",),
    "Roslyn": ("csharp",),
    "rust-analyzer": ("rust",),
}


def definition_languages(workspace: "SemanticWorkspace | PathOwners") -> tuple[str, ...]:
    """Only advertise providers with a supported source scope."""
    from synapse.core.watch import PathOwners

    if isinstance(workspace, PathOwners):
        languages = tuple(
            lang
            for lang, host in workspace.owners.items()
            if host is not None and lang in definition_languages(host)
        )
        if any(
            host and "go" in definition_languages(host) for host in workspace.go_modules.values()
        ):
            return (*languages, "go")
        return languages
    languages = _LANGUAGES.get(workspace.provider, ())
    if workspace.provider == "TypeScript" and workspace.path_languages == ("typescript", "tsx"):
        return workspace.path_languages
    return languages if workspace.path_languages == languages else ()


_ROSLYN_WAIT_SECONDS = 5.0


async def await_call_use(
    index: SymbolIndex,
    workspace: "SemanticWorkspace | PathOwners",
    caller: str,
    line: int,
    column: int,
) -> str:
    """Wait only for an existing Roslyn job, outside the index read and monitor lock."""
    from synapse.core.watch import PathOwners

    host = workspace.owners.get("csharp") if isinstance(workspace, PathOwners) else workspace
    if not host or definition_languages(host) != ("csharp",):
        return inspect_call_use(index, workspace, caller, line, column)
    pending = host.pending_analysis()
    if not pending or not is_trusted(host.root):
        return inspect_call_use(index, workspace, caller, line, column)
    with index.read_session() as reads:
        owner = _owner(reads, caller)
    if not owner or owner.language != "csharp":
        return inspect_call_use(index, workspace, caller, line, column)

    generation, job = pending
    # Cancellation of one client must never cancel shared analysis.
    done, _ = await asyncio.wait([asyncio.wrap_future(job)], timeout=_ROSLYN_WAIT_SECONDS)
    if not done:
        gap = "pending" if is_trusted(host.root) else "untrusted"
        return render_definition({"gap": gap}, "saved-csharp-definition")
    with index.read_session() as reads:
        return _inspect_use(reads, host, caller, line, column, host.provider, expected=generation)


def resolve_call_use(
    index: SymbolIndex,
    workspace: "SemanticWorkspace | PathOwners",
    caller: str,
    line: int,
    column: int,
    *,
    previous: "SemanticWorkspace | None" = None,
    stop: Event | None = None,
) -> str:
    """Run one explicit lookup on a fresh host, outside the index read transaction."""
    from synapse.core.watch import PathOwners

    if is_trusted(workspace.root):
        with index.read_session() as reads:
            owner = _owner(reads, caller)
        if not owner:
            return render_definition({"gap": "unknown-caller"}, "saved-call-definition")
        host = (
            workspace.owner_for(owner.language, owner.file_path)
            if isinstance(workspace, PathOwners)
            else workspace
        )
        if host and owner.language in definition_languages(host):
            host.analyze_once(previous, stop)
        elif host:
            return render_definition({"gap": "unsupported-site"}, "saved-call-definition")
    return inspect_call_use(index, workspace, caller, line, column)


def inspect_call_use(
    index: SymbolIndex,
    workspace: "SemanticWorkspace | PathOwners",
    caller: str,
    line: int,
    column: int,
) -> str:
    """Select the approved monitor by caller language and file, never by target spelling."""
    from synapse.core.watch import PathOwners

    if not is_trusted(workspace.root):
        return render_definition({"gap": "untrusted"}, "saved-call-definition")
    with index.read_session() as reads:
        if isinstance(workspace, PathOwners):
            owner = _owner(reads, caller)
            if not owner:
                return render_definition({"gap": "unknown-caller"}, "saved-call-definition")
            host = workspace.owner_for(owner.language, owner.file_path)
        else:
            host = workspace
        if not host or not definition_languages(host):
            return render_definition({"gap": "unavailable"}, "saved-call-definition")
        return _inspect_use(reads, host, caller, line, column, host.provider)


def _owner(reads: ReadProjections, caller: str) -> Symbol | None:
    if is_symbol_handle(caller):
        return reads.get_symbols_by_handles([caller]).get(caller)
    return reads.get_symbols_by_ids([caller]).get(caller)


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
    index: SymbolIndex | ReadProjections,
    host: "SemanticWorkspace",
    caller: str,
    line: int,
    column: int,
    provider: str,
    *,
    site_id: str | None = None,
    expected: Snapshot | None = None,
) -> str:
    kotlin = provider == "kotlinc"
    if not is_trusted(host.root):
        item: dict[str, object] = {"gap": "untrusted"}
    elif (snapshot := host.current()) is None:
        item = {"gap": host.failure_reason}
    elif expected is not None and snapshot is not expected:
        item = {"gap": "pending"}
    elif site_id is not None and site_id != _site_id(snapshot, caller, line, column):
        item = {"gap": "stale"}
    else:
        item = json.loads(
            _inspect_call_target(
                index, host, snapshot, caller, line, column, provider, kotlin_target=kotlin
            )
        )
        if "gap" not in item:
            item.update(provider=provider)
            item.setdefault("role", "call")
    scope = "jvm" if provider == "jvm-bytecode" else _LANGUAGES[provider][0]
    return render_definition(item, f"saved-{scope}-definition")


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
    return _inspect_call_target(index, host, request, caller, line, column, "javac")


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
    return _inspect_call_target(index, host, request, caller, line, column, "kotlinc")


def _inspect_call_target(
    index: SymbolIndex | ReadProjections,
    host: "SemanticWorkspace",
    request: Snapshot,
    caller: str,
    line: int,
    column: int,
    provider: str,
    *,
    kotlin_target: bool = False,
) -> str:
    root = host.root
    if not is_trusted(root):
        return _gap("untrusted")
    if request.root != root or request.provider != provider or host.current() != request:
        return _gap("stale")
    if type(line) is not int or line < 1:
        return _gap("outside-caller")
    if type(column) is not int or column < 1:
        return _gap("bad-column")
    with index.read_session() if isinstance(index, SymbolIndex) else nullcontext(index) as reads:
        owner = _owner(reads, caller)
        if not owner:
            return _gap("unknown-caller")
        caller = symbol_handle(owner.id)
        languages = host.path_languages if provider == "TypeScript" else _LANGUAGES[provider]
        if owner.language not in languages:
            return _gap("unsupported-site")
        if owner.language == "java" and owner.kind != SymbolKind.METHOD:
            return _gap("unsupported-site")
        if owner.language == "kotlin" and (
            owner.kind != SymbolKind.FUNCTION or owner.container_id is not None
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
        if (fact.site.file, fact.site.start) != (file, offset):
            return _gap("unsupported-site")
        if fact.role != "call" and not (provider == "TypeScript" and fact.role == "declaration"):
            return _gap("unsupported-site")
        hit = _bound_target(
            reads, fact, request, caller, line, column, max_lines=5, kotlin_target=kotlin_target
        )
        if isinstance(hit, str):
            return hit
        if fact.role == "declaration":
            hit["role"] = "declaration"
        result = serialize(hit)
    if host.current() != request:
        return _gap("stale")
    if not is_trusted(root):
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
    return _target_source(reads, fact, request, bound.handle, max_lines, kotlin_target)


def _target_source(
    reads: ReadProjections,
    fact: Evidence,
    request: Snapshot,
    handle: str,
    max_lines: int,
    kotlin_target: bool = False,
) -> dict[str, object] | str:
    target = reads.get_symbols_by_handles([handle]).get(handle)
    if not target:
        return _gap("unsupported-site")
    if fact.role == "declaration" and target.kind != SymbolKind.METHOD:
        return _gap("unsupported-site")
    if kotlin_target or (request.provider == "jvm-bytecode" and target.language == "kotlin"):
        if (
            target.language != "kotlin"
            or target.kind != SymbolKind.FUNCTION
            or target.container_id is not None
        ):
            return _gap("unsupported-site")
    elif request.provider in ("javac", "kotlinc", "jvm-bytecode"):
        if target.language != "java" or target.kind != SymbolKind.METHOD:
            return _gap("unsupported-site")
    elif target.language not in _LANGUAGES[request.provider]:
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
        h=handle,
        file=target.file_path,
        line=src.start_line,
        source=src.text,
        truncated=src.truncated,
    )


def _site_id(snapshot: Snapshot, caller: str, line: int, column: int) -> str:
    """Bind the saved position to the same approved root and publication."""
    key = f"{snapshot.root}\0{snapshot.generation}\0{caller}\0{line}\0{column}"
    return f"u_{caller[2:]}@{line}.{column}:{symbol_handle(key)[2:]}"


def inspect_site(
    reads: ReadProjections, workspace: "SemanticWorkspace | PathOwners | None", site_id: str
) -> str:
    from synapse.core.watch import PathOwners

    match = re.fullmatch(
        r"u_([A-Za-z0-9_-]{22})@([1-9][0-9]{0,8})\.([1-9][0-9]{0,8}):[A-Za-z0-9_-]{22}", site_id
    )
    if not match:
        return render_definition({"gap": "invalid-site"}, "saved-call-definition")
    host = workspace.owners.get("csharp") if isinstance(workspace, PathOwners) else workspace
    if not host or host.provider != "Roslyn" or host.path_languages != ("csharp",):
        return render_definition({"gap": "unavailable"}, "saved-call-definition")
    digest, line, column = match.groups()
    return _inspect_use(
        reads, host, "s_" + digest, int(line), int(column), host.provider, site_id=site_id
    )


def published_call(reads: ReadProjections, raw: str, batch: CallBatch) -> str | None:
    """Show a single overload directly or offer a choice in source order."""
    page = json.loads(raw)
    if len(page.get("symbols", ())) != 1:
        return None
    entry = page["symbols"][0]
    src = entry.get("src")
    groups = entry.get("callees", ())
    if not src or not src.get("text") or entry.get("out_omitted") or len(groups) != 1:
        return None
    group = groups[0]
    if group[0] is not None or len(group) != 5 or not group[4]:
        return None
    lines = []
    for file, line, resolution, _, usage in group[4]:
        if (
            file != entry["f"]
            or resolution != "ambiguous"
            or usage != "invocation"
            or line is None
            or not src["lines"][0] <= line <= src["lines"][1]
        ):
            return None
        lines.append(line)
    caller = entry["h"]
    owner = reads.get_symbols_by_handles([caller]).get(caller)
    if not owner or owner.language != "csharp":
        return None
    facts = batch.candidates(owner, False, len(lines))
    if not facts or len(facts) != len(lines):
        return None
    choices = []
    for fact, line in zip(sorted(facts, key=lambda x: x.site.start), sorted(lines), strict=True):
        bound = bind(reads, fact, batch.snapshot)
        site = bound.call_site
        if (
            bound.gap
            or not bound.handle
            or bound.owner_handle != caller
            or not site
            or site.start_line != line
            or not site.start_byte_col
            or (site.to_qualified_name or site.to_name) != group[1]
        ):
            return None
        column = site.start_byte_col
        if len(lines) > 1:
            choices.append(
                dict(
                    name=group[1],
                    use=[line, column],
                    id=_site_id(batch.snapshot, caller, line, column),
                )
            )
            continue
        hit = _target_source(reads, fact, batch.snapshot, bound.handle, 5)
        if isinstance(hit, str) or len(serialize(hit).encode()) > _TARGET_BYTES:
            return None
        page["published_calls"] = [
            dict(use=[line, column], provider=batch.snapshot.provider, role=fact.role, **hit)
        ]
        return fit_enrichment(page)
    page["call_sites"] = choices
    return fit_enrichment(page)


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
    return fit_enrichment(page)
