"""Read a fixed Java call from an embedding host's published javac generation."""

import os
from typing import TYPE_CHECKING

from synapse.core.index import SymbolIndex, hash_source, read_verified_source_window
from synapse.core.models import SymbolKind
from synapse.core.navigation.budget import serialize
from synapse.core.semantics import Snapshot, bind

if TYPE_CHECKING:
    from synapse.core.watch import SemanticWorkspace


def _gap(reason: str) -> str:
    return serialize({"gap": reason})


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
    root = host.root
    if os.getenv("SYNAPSE_TRUSTED_WORKSPACE") != str(root):
        return _gap("untrusted")
    if request.root != root or request.provider != "javac" or host.current() != request:
        return _gap("stale")
    if type(line) is not int or line < 1:
        return _gap("outside-caller")
    if type(column) is not int or column < 1:
        return _gap("bad-column")
    with index.read_session() as reads:
        owner = reads.get_symbols_by_handles([caller]).get(caller)
        if not owner:
            return _gap("unknown-caller")
        if owner.language != "java" or owner.kind != SymbolKind.METHOD:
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
        if not target or target.language != "java" or target.kind != SymbolKind.METHOD:
            return _gap("unsupported-site")
        window = read_verified_source_window(
            root,
            target,
            start_line=target.start_line,
            max_lines=5,
            content_hash=hashes[target.file_path],
        )
        if not window.slice:
            return _gap("stale" if window.stale else "unavailable")
        src = window.slice
        result = serialize(
            dict(
                h=bound.handle,
                file=target.file_path,
                line=src.start_line,
                source=src.text,
                truncated=src.truncated,
            )
        )
    if host.current() != request:
        return _gap("stale")
    if os.getenv("SYNAPSE_TRUSTED_WORKSPACE") != str(root):
        return _gap("untrusted")
    return result if len(result.encode()) <= 1024 else _gap("budget")
