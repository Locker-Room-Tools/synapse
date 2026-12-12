"""Compare bounded fixed and syntax-aware snippets at frozen Python invocation sites."""

import argparse
import ast
import io
import json
import random
import sqlite3
import tokenize
from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

from synapse.core.index import hash_source
from synapse.core.workspace import db_path

RADIUS = 4
MAX_LINES = 2 * RADIUS + 1
SITES = """
SELECT s.handle, s.file_path, s.start_line, s.end_line,
       r.start_line, r.start_byte_col, r.to_name, f.content_hash
FROM relations AS r
JOIN symbols AS s ON s.id = r.from_symbol_id
JOIN files AS f ON f.id = r.file_id AND f.id = s.file_id
WHERE s.language = 'python' AND s.kind IN ('function', 'method')
  AND r.kind = 'references' AND r.usage_kind = 'invocation'
  AND r.resolution IN ('exact', 'scoped') AND r.to_symbol_id IS NOT NULL
  AND r.start_line BETWEEN s.start_line AND s.end_line
  AND r.start_byte_col IS NOT NULL AND r.to_name IS NOT NULL
ORDER BY s.file_path, r.start_line, r.start_byte_col, r.id
"""


@dataclass(frozen=True, slots=True)
class Site:
    caller: str
    file: str
    start: int
    end: int
    line: int
    column: int
    name: str
    original_hash: str


@dataclass(frozen=True, slots=True, order=True)
class Span:
    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start + 1

    def contains(self, other: "Span") -> bool:
        return self.start <= other.start <= other.end <= self.end


@dataclass(frozen=True, slots=True)
class Window:
    spans: tuple[Span, ...]
    omitted: tuple[Span, ...]
    text: tuple[str, ...]
    full_call: bool
    full_guard: bool | None


@dataclass(frozen=True, slots=True)
class Comparison:
    status: str
    fixed: Window | None = None
    ast: Window | None = None


def call_key(call: ast.Call) -> tuple[int, int, str] | None:
    target = call.func
    if isinstance(target, ast.Name):
        return target.lineno, target.col_offset + 1, target.id
    if isinstance(target, ast.Attribute) and target.end_col_offset is not None:
        return (
            target.end_lineno or target.lineno,
            target.end_col_offset - len(target.attr.encode("utf-8")) + 1,
            target.attr,
        )
    return None


def nearest_guard(
    call: ast.Call, parents: dict[ast.AST, ast.AST], source: str, lines: list[str]
) -> Span | None:
    node: ast.AST = call
    while (parent := parents.get(node)) is not None:
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            return None
        if isinstance(parent, ast.If) and node in parent.body:
            test = parent.test
            if test.end_lineno is None or test.end_col_offset is None:
                return None
            test_end = (
                test.end_lineno,
                len(lines[test.end_lineno - 1].encode("utf-8")[: test.end_col_offset].decode()),
            )
            for token in tokenize.generate_tokens(io.StringIO(source).readline):
                if token.start >= test_end and token.string == ":":
                    return Span(parent.lineno, token.end[0])
        node = parent
    return None


def merge_spans(spans: tuple[Span, ...]) -> tuple[Span, ...]:
    merged: list[Span] = []
    for span in sorted(spans):
        if merged and span.start <= merged[-1].end + 1:
            previous = merged[-1]
            merged[-1] = Span(previous.start, max(previous.end, span.end))
        else:
            merged.append(span)
    return tuple(merged)


def window(
    spans: tuple[Span, ...], bounds: Span, lines: list[str], call: Span, guard: Span | None
) -> Window:
    omitted: list[Span] = []
    cursor = bounds.start
    for span in spans:
        if cursor < span.start:
            omitted.append(Span(cursor, span.start - 1))
        cursor = span.end + 1
    if cursor <= bounds.end:
        omitted.append(Span(cursor, bounds.end))
    return Window(
        spans=spans,
        omitted=tuple(omitted),
        text=tuple("\n".join(lines[span.start - 1 : span.end]) for span in spans),
        full_call=any(span.contains(call) for span in spans),
        full_guard=None if guard is None else any(span.contains(guard) for span in spans),
    )


def compare(source_bytes: bytes, site: Site, indexed_hash: str) -> Comparison:
    if site.original_hash != indexed_hash or hash_source(source_bytes) != indexed_hash:
        return Comparison("stale")
    try:
        source = source_bytes.decode("utf-8").replace("\r\n", "\n")
        tree = ast.parse(source)
    except (SyntaxError, UnicodeError, ValueError):
        return Comparison("unsupported_source")
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    key = site.line, site.column, site.name.rsplit(".", 1)[-1]
    matches = [node for node in parents if isinstance(node, ast.Call) and call_key(node) == key]
    if len(matches) != 1:
        return Comparison("ambiguous_site" if matches else "unmatched_site")
    call_node = matches[0]
    call = Span(call_node.lineno, call_node.end_lineno or call_node.lineno)
    bounds = Span(site.start, site.end)
    lines = source.removesuffix("\n").split("\n")
    if not bounds.contains(call) or bounds.end > len(lines):
        return Comparison("outside_symbol")
    guard = nearest_guard(call_node, parents, source, lines)
    if guard is not None and not bounds.contains(guard):
        guard = None
    fixed = window(
        (Span(max(bounds.start, site.line - RADIUS), min(bounds.end, site.line + RADIUS)),),
        bounds,
        lines,
        call,
        guard,
    )
    if call.length > MAX_LINES:
        return Comparison("oversized_call", fixed, fixed)
    status = "compared"
    spans: tuple[Span, ...] = (call,)
    if guard is not None:
        combined = merge_spans((call, guard))
        if sum(span.length for span in combined) <= MAX_LINES:
            spans = combined
        else:
            status = "oversized_guard"
    return Comparison(status, fixed, window(spans, bounds, lines, call, guard))


def replay(root: Path, limit: int, seed: int, *, details: bool) -> dict[str, object]:
    database = db_path(root)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.execute("BEGIN")
        sites = [Site(*row) for row in connection.execute(SITES)]
    selected = random.Random(seed).sample(sites, min(limit, len(sites)))
    counts: Counter[str] = Counter()
    coverage: Counter[str] = Counter()
    for site in selected:
        try:
            source = (root / site.file).read_bytes()
        except OSError:
            result = Comparison("unreadable_source")
        else:
            result = compare(source, site, site.original_hash)
        counts[result.status] += 1
        if details:
            print(json.dumps({"site": asdict(site), **asdict(result)}))
        if result.fixed is None or result.ast is None:
            continue
        coverage["paired"] += 1
        coverage["guarded"] += result.fixed.full_guard is not None
        for label, snippet in (("fixed", result.fixed), ("ast", result.ast)):
            coverage[f"{label}_full_call"] += snippet.full_call
            coverage[f"{label}_full_guard"] += snippet.full_guard is True
            coverage[f"{label}_source_chars"] += sum(map(len, snippet.text))
            coverage[f"{label}_json_chars"] += len(
                json.dumps(asdict(snippet), separators=(",", ":"))
            )
        for goal in ("full_call", "full_guard"):
            old, new = getattr(result.fixed, goal), getattr(result.ast, goal)
            coverage[f"{goal}_gains"] += old is False and new is True
            coverage[f"{goal}_losses"] += old is True and new is False
    return {
        "population": len(sites),
        "sample": len(selected),
        "seed": seed,
        "max_lines": MAX_LINES,
        "statuses": dict(counts),
        "coverage": dict(coverage),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--limit", type=int, default=128)
    parser.add_argument("--seed", type=int, default=822)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    root = args.workspace.resolve(strict=True)
    print(json.dumps(replay(root, args.limit, args.seed, details=args.details), sort_keys=True))


if __name__ == "__main__":
    main()
