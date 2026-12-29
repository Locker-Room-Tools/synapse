"""Hash-verified source around one requested line of an indexed symbol."""

import json
from pathlib import Path

from synapse.core.index import (
    ReadProjections,
    is_symbol_handle,
    read_verified_source_window,
    symbol_handle,
)
from synapse.core.navigation.budget import DropStep, enforce_budget, fit_enrichment
from synapse.core.navigation.render import handle_hint

LINE_RADIUS = 4
_MAX_CALLS = 8


def _window_payload(meta: dict[str, object], *, returned: bool) -> dict[str, object]:
    return {
        "coverage": {"scope": "selected-symbol-source-window", "window_returned": returned},
        "payload_complete": bool(meta["complete"]),
        "budget": meta,
    }


def _rejected_window(meta: dict[str, object], reason: str) -> dict[str, object]:
    return {"window_rejected": reason, **_window_payload(meta, returned=False)}


def inspect_line_window(
    reads: ReadProjections, workspace_root: Path, key: str, line: int, token_budget: int
) -> str:
    """Resolve and verify the source using the caller's index snapshot."""

    def rejected(reason: str) -> str:
        def assemble(meta: dict[str, object]) -> dict[str, object]:
            payload = _rejected_window(meta, reason)
            if reason == "unknown-symbol":
                payload.update(handle_hint([key]))
            return payload

        return enforce_budget(assemble, (), assemble, token_budget=token_budget)

    symbols = (
        reads.get_symbols_by_handles([key])
        if is_symbol_handle(key)
        else reads.get_symbols_by_ids([key])
    )
    symbol = symbols.get(key)
    if symbol is None:
        return rejected("unknown-symbol")
    if not symbol.start_line <= line <= symbol.end_line:
        return rejected("out-of-range")
    content_hash = reads.content_hashes_by_path([symbol.file_path]).get(symbol.file_path)
    if not content_hash:
        return rejected("source-unavailable")

    start = max(symbol.start_line, line - LINE_RADIUS)
    end = min(symbol.end_line, line + LINE_RADIUS)
    verified = read_verified_source_window(
        workspace_root,
        symbol,
        start_line=start,
        max_lines=end - start + 1,
        content_hash=content_hash,
    )
    if verified.stale:
        return rejected("stale")
    source = verified.slice
    if source is None or not source.start_line <= line <= source.end_line:
        return rejected("source-unavailable")

    target_only = False
    handle = symbol_handle(symbol.id)

    def assemble(meta: dict[str, object]) -> dict[str, object]:
        first, last = (line, line) if target_only else (source.start_line, source.end_line)
        text = source.text.split("\n")[line - source.start_line] if target_only else source.text
        window = {
            "h": handle,
            "file": symbol.file_path,
            "symbol_lines": [symbol.start_line, symbol.end_line],
            "line": line,
            "lines": [first, last],
            "omitted_before": first - symbol.start_line,
            "omitted_after": symbol.end_line - last,
            "text": text,
        }
        return {"window": window, **_window_payload(meta, returned=True)}

    def drop_context() -> bool:
        nonlocal target_only
        target_only = True
        return source.start_line != source.end_line

    def minimal(meta: dict[str, object]) -> dict[str, object]:
        meta["complete"] = False
        return _rejected_window(meta, "source-over-budget")

    raw = enforce_budget(
        assemble, (DropStep("source", drop_context),), minimal, token_budget=token_budget
    )
    page = json.loads(raw)
    if "window" not in page:
        return raw
    calls = reads.calls_on_line(symbol, line, limit=_MAX_CALLS + 1)
    if not calls:
        return raw
    window = page["window"]
    window["calls"] = [{"name": name, "column": col} for name, col in calls[:_MAX_CALLS]]
    if len(calls) > _MAX_CALLS:
        window["calls_truncated"] = True
    if enriched := fit_enrichment(page):
        return enriched
    del window["calls"]
    window["calls_truncated"] = True
    return fit_enrichment(page) or raw
