"""Hash-verified Python call and branch source at one indexed line."""

import os
from pathlib import Path

from tree_sitter import Node, Parser

from synapse.core.index import ReadProjections, hash_source, is_symbol_handle, symbol_handle
from synapse.core.languages import GrammarNotInstalledError, get_installed_language
from synapse.core.navigation.budget import DropStep, enforce_budget
from synapse.core.navigation.preview import read_bounded_source

_MAX_FILE_BYTES = 128 * 1024
_MAX_COLUMNS = 8
_BRANCH_BODIES = {
    "if_statement": "consequence",
    "elif_clause": "consequence",
    "else_clause": "body",
}
_SCOPE_BOUNDARIES = {
    "class_definition",
    "dictionary_comprehension",
    "function_definition",
    "generator_expression",
    "lambda",
    "list_comprehension",
    "set_comprehension",
}


def _payload(
    meta: dict[str, object], *, returned: bool, header_omitted: bool = False
) -> dict[str, object]:
    return {
        "coverage": {
            "scope": "selected-symbol-call-snippet",
            "snippet_returned": returned,
            "header_omitted": header_omitted,
            "exhaustive": False,
        },
        "payload_complete": bool(meta["complete"]),
        "budget": meta,
    }


def _rejected(meta: dict[str, object], reason: str) -> dict[str, object]:
    return {"snippet_rejected": reason, **_payload(meta, returned=False)}


def _calls_at_line(root: Node, row: int, column: int | None) -> list[tuple[Node, int | None]]:
    calls: list[tuple[Node, int | None]] = []
    pending = [root]
    while pending:
        node = pending.pop()
        if not node.start_point.row <= row <= node.end_point.row:
            continue
        if node.type == "call":
            target = node.child_by_field_name("function")
            # Match the identifier captured by queries/python/references.scm.
            if target is not None and target.type == "attribute":
                target = target.child_by_field_name("attribute")
            if target is not None and target.start_point.row == row:
                # Unsupported targets still make a line ambiguous, but have no selector.
                offset = target.start_point.column + 1 if target.type == "identifier" else None
                if column is None or column == offset:
                    calls.append((node, offset))
        pending.extend(node.named_children)
    return calls


def _branch_header(call: Node, first_line: int) -> tuple[Node, Node] | None:
    body = call.parent
    while body is not None and body.type not in _SCOPE_BOUNDARIES:
        branch = body.parent
        if branch is None or branch.start_point.row + 1 < first_line:
            break
        field = _BRANCH_BODIES.get(branch.type)
        owner = branch.parent
        is_if_else = branch.type != "else_clause" or (
            owner is not None and owner.type == "if_statement"
        )
        if is_if_else and field is not None and branch.child_by_field_name(field) == body:
            for child in branch.children:
                if child.type == ":":
                    return branch, child
        body = branch
    return None


def _span(data: bytes, start: Node, end: Node) -> dict[str, object]:
    return {
        "text": data[start.start_byte : end.end_byte].decode("utf-8"),
        "lines": [start.start_point.row + 1, end.end_point.row + 1],
    }


def inspect_snippet(
    reads: ReadProjections,
    workspace_root: Path,
    key: str,
    line: int,
    token_budget: int,
    *,
    column: int | None = None,
) -> str:
    """Return a call and optional branch header from the caller's index snapshot.

    ``column`` is the one-based UTF-8 byte column of the callee identifier.
    ``omitted_lines`` counts whole symbol lines touched by neither slice. Text
    outside the exact AST spans can also be absent on the returned lines.
    """

    def rejected(reason: str, columns: list[int] | None = None) -> str:
        def assemble(meta: dict[str, object]) -> dict[str, object]:
            result = _rejected(meta, reason)
            if columns is not None:
                result["columns"] = columns[:_MAX_COLUMNS]
                result["columns_omitted"] = max(0, len(columns) - _MAX_COLUMNS)
            return result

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
    if symbol.language != "python":
        return rejected("unsupported-language")
    if os.name != "posix":
        return rejected("unsupported-platform")
    content_hash = reads.content_hashes_by_path([symbol.file_path]).get(symbol.file_path)
    if not content_hash:
        return rejected("source-unavailable")

    try:
        data = read_bounded_source(workspace_root, Path(symbol.file_path), _MAX_FILE_BYTES)
    except (OSError, ValueError):
        return rejected("source-unavailable")
    if len(data) > _MAX_FILE_BYTES:
        return rejected("source-too-large")
    if hash_source(data) != content_hash:
        return rejected("stale")

    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return rejected("malformed-source")
    try:
        root = Parser(get_installed_language("python")).parse(data).root_node
    except GrammarNotInstalledError:
        return rejected("grammar-unavailable")
    if root.has_error:
        return rejected("malformed-source")
    calls = _calls_at_line(root, line - 1, column)
    if not calls:
        return rejected("no-call")
    if len(calls) > 1:
        columns = sorted(
            offset
            for candidate, offset in calls
            if offset is not None
            and candidate.start_point.row + 1 >= symbol.start_line
            and candidate.end_point.row + 1 <= symbol.end_line
        )
        return rejected("ambiguous-call", columns)
    call, offset = calls[0]
    if offset is None:
        return rejected("no-call")
    if call.start_point.row + 1 < symbol.start_line or call.end_point.row + 1 > symbol.end_line:
        return rejected("call-out-of-range")

    call_span = _span(data, call, call)
    handle = symbol_handle(symbol.id)
    header = _branch_header(call, symbol.start_line)
    header_span = _span(data, *header) if header is not None else None
    header_omitted = False

    def assemble(meta: dict[str, object]) -> dict[str, object]:
        first_row, last_row = call.start_point.row, call.end_point.row
        covered = last_row - first_row + 1
        snippet = {
            "h": handle,
            "file": symbol.file_path,
            "line": line,
            "symbol_lines": [symbol.start_line, symbol.end_line],
            "call": call_span,
        }
        if column is not None:
            snippet["column"] = column
        if header is not None and not header_omitted:
            snippet["header"] = header_span
            # A single-line suite can share the last header line with the call.
            covered += min(first_row - 1, header[1].end_point.row) - header[0].start_point.row + 1
        snippet["omitted_lines"] = symbol.end_line - symbol.start_line + 1 - covered
        return {
            "snippet": snippet,
            **_payload(meta, returned=True, header_omitted=header_omitted),
        }

    def drop_header() -> bool:
        nonlocal header_omitted
        header_omitted = header is not None
        return header_omitted

    def minimal(meta: dict[str, object]) -> dict[str, object]:
        meta["complete"] = False
        return _rejected(meta, "source-over-budget")

    return enforce_budget(
        assemble, (DropStep("header", drop_header),), minimal, token_budget=token_budget
    )
