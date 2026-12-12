"""Recover declarations swallowed by a top-level conditional parse error."""

import re
from bisect import bisect_left

from tree_sitter import Language, Node, Parser, Query, QueryCursor

type Match = tuple[int, dict[str, list[Node]]]
type Header = tuple[int, int, int, int]

# Only isolated, single-line expression fragments. Never guess which
# configuration is active or add call evidence from a retry tree.
_FRAGMENT = re.compile(
    rb"(?m)^[ \t]*#[ \t]*if(?:def|ndef)?[ \t]+[\w \t!()]+\r?\n"
    rb"([ \t\w().,?!=&|*+<>-]+[:|&])[\t ]*\r?\n"
    rb"[ \t]*#[ \t]*endif[ \t]*\r?$"
)


def recover_functions(
    source: bytes, grammar: Language, query: Query, matches: list[Match]
) -> list[Match]:
    """Require the same top-level name and span with the fragments present and absent."""
    errors: list[Node] = []
    ranges: list[re.Match[bytes]] = []
    for _, match in matches:
        for error in match.get("recover.conditional", ()):
            for fragment in _FRAGMENT.finditer(source, error.start_byte, error.end_byte):
                marker = source.index(b"#", fragment.start(), fragment.start(1))
                directive = error.descendant_for_byte_range(marker, marker + 1)
                if directive is None or directive.type not in {"#if", "#ifdef", "#ifndef"}:
                    continue
                ranges.append(fragment)
                if not errors or errors[-1] != error:
                    errors.append(error)
    if not ranges:
        return []
    existing = sorted(
        m["definition.function"][0].byte_range for _, m in matches if "definition.function" in m
    )

    def declarations(include: bool) -> dict[Header, Match]:
        data = bytearray(source)
        for fragment in ranges:
            masked = re.sub(rb"[^\r\n]", b" ", fragment[0])
            data[fragment.start() : fragment.end()] = masked
            if include:
                data[fragment.start(1) : fragment.end(1)] = fragment[1]
        parser = Parser(grammar)
        parser.included_ranges = [error.range for error in errors]
        tree = parser.parse(bytes(data))
        cursor = QueryCursor(query)
        cursor.set_max_start_depth(1)
        result: dict[Header, Match] = {}
        for match in cursor.matches(tree.root_node):
            captures = match[1]
            if "definition.function" not in captures:
                continue
            fn = captures["definition.function"][0]
            if fn.parent != tree.root_node:
                continue
            start, end = fn.byte_range
            if not any(err.start_byte <= start and end <= err.end_byte for err in errors):
                continue
            i = bisect_left(existing, (end, 0))
            if i and existing[i - 1][1] > start:
                continue
            name = captures["name"][0]
            if name.text == source[name.start_byte : name.end_byte]:
                result[start, end, name.start_byte, name.end_byte] = match
        return result

    enabled = declarations(True)
    if not enabled:
        return []
    disabled = declarations(False)
    return [match for key, match in enabled.items() if key in disabled]
