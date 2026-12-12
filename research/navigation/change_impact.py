"""Offline Git-to-symbol replay with conservative reverse call witnesses."""

import argparse
import ast
import json
import os
import subprocess
import tempfile
from collections import defaultdict, deque
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from synapse.core.index import ReadProjections, SymbolIndex, is_test_path, symbol_handle
from synapse.core.indexing import hash_source, index_workspace, parse_source
from synapse.core.languages import detect_language, is_call_usage
from synapse.core.models import Relation, RelationKind, Symbol, SymbolKind
from synapse.core.navigation.call_path import MAX_ROWS, _inside, _neighbors
from synapse.core.workspace import db_file_path

MAX_FILES = 32
MAX_CHANGES = 32
MAX_BYTES = 512 * 1024
MAX_TESTS = 5
MAX_NODES = 64
MAX_DEPTH = 3

type Key = tuple[str, str]
type Hop = tuple[Symbol, Relation]


@dataclass(frozen=True)
class Delta:
    before: str | None
    after: str | None


def _git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args], timeout=30)


def _paths(root: Path, commit: str) -> list[Delta]:
    raw = _git(
        root,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--name-status",
        "-z",
        "--find-renames",
        commit,
        "--",
    )
    parts = iter(raw.decode().split("\0")[:-1])
    result = []
    for status in parts:
        name = next(parts)
        if status.startswith("R"):
            result.append(Delta(name, next(parts)))
        elif status in {"A", "M", "D"}:
            result.append(Delta(None if status == "A" else name, None if status == "D" else name))
        else:
            raise ValueError(f"Unsupported Git status {status} for {name}")
    others = _git(root, "ls-files", "--others", "--exclude-standard", "-z")
    result.extend(Delta(None, name) for name in others.decode().split("\0") if name)
    return result


def _key(symbol: Symbol) -> Key:
    return symbol.kind.value, symbol.qualified_name or symbol.name


def _headers(data: bytes) -> dict[tuple[int, str], str]:
    """Python's indexed signature can include the body of a one-line function."""
    tree = ast.parse(data)
    result = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            node.body = []
            result[node.lineno, node.name] = ast.dump(node)
    return result


def _touched(symbols: list[Symbol], lines: set[int]) -> tuple[set[Key], int]:
    owners: dict[int, Key] = {}
    for item in sorted(symbols, key=lambda s: s.end_byte - s.start_byte):
        for line in range(item.start_line, item.end_line + 1):
            if line in lines:
                owners.setdefault(line, _key(item))
    return set(owners.values()), len(lines) - len(owners)


def _test(symbol: Symbol) -> bool:
    return (
        symbol.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD)
        and is_test_path(symbol.file_path)
        and symbol.name.lower().startswith("test")
    )


def related_tests(reads: ReadProjections, start: Symbol) -> dict[str, object]:
    """One shortest witness per candidate. Do not follow heuristic or non-call edges."""
    queue: deque[tuple[Symbol, list[Hop]]] = deque([(start, [])])
    seen = {start.id}
    languages: dict[str, str] = {}
    limits: set[str] = set()
    hits = []
    while queue:
        node, chain = queue.popleft()
        if len(chain) == MAX_DEPTH:
            limits.add("depth")
            continue
        pending: dict[str, Relation] = {}
        for edge in _neighbors(reads, node, True, languages, limits):
            if edge.from_symbol_id and edge.from_symbol_id not in seen:
                pending.setdefault(edge.from_symbol_id, edge)
        if len(pending) > MAX_NODES - len(seen):
            limits.add("nodes")
        ids = list(pending)[: MAX_NODES - len(seen)]
        batch = reads.get_symbols_by_ids(ids)
        for key in ids:
            caller, edge = batch.get(key), pending[key]
            if not caller or not _inside(edge, caller):
                limits.add("endpoint")
                continue
            seen.add(key)
            path = [(caller, edge), *chain]
            if _test(caller):
                hits.append(path)
            else:
                queue.append((caller, path))
    hits.sort(
        key=lambda path: (len(path), sum(e.resolution != "exact" for _, e in path), path[0][0].id)
    )
    hints: dict[str, dict[str, object]] = {}
    possible = [
        e
        for e in reads.incoming_prefix(start.id, limit=MAX_ROWS)
        if e.kind is RelationKind.REFERENCES
        and e.resolution == "unique-name"
        and e.from_symbol_id
        and e.from_symbol_id not in seen
        and is_test_path(e.from_file_path)
    ]
    callers = reads.get_symbols_by_ids([e.from_symbol_id for e in possible if e.from_symbol_id])
    for edge in possible:
        caller = callers.get(edge.from_symbol_id or "")
        if (
            caller
            and _test(caller)
            and _inside(edge, caller)
            and is_call_usage(caller.language, edge.usage_kind)
        ):
            hints.setdefault(
                caller.id,
                dict(
                    test=caller.qualified_name or caller.name,
                    file=edge.from_file_path,
                    line=edge.start_line,
                    resolution=edge.resolution,
                    confidence=edge.confidence,
                    usage=edge.usage_kind,
                ),
            )
    return dict(
        unverified=list(hints.values())[:MAX_TESTS],
        unverified_omitted=max(0, len(hints) - MAX_TESTS),
        candidates=[
            dict(
                test=s[0][0].qualified_name or s[0][0].name,
                h=symbol_handle(s[0][0].id),
                via=[
                    [
                        c.name,
                        e.from_file_path,
                        e.start_line,
                        e.resolution,
                        e.confidence,
                        e.usage_kind,
                    ]
                    for c, e in s
                ],
            )
            for s in hits[:MAX_TESTS]
        ],
        omitted=max(0, len(hits) - MAX_TESTS),
        visited=len(seen),
        limits=sorted(limits),
    )


def _changes(
    root: Path, commit: str, delta: Delta, reads: ReadProjections, remaining: int
) -> tuple[dict[str, object], int]:
    before, after = delta.before, delta.after
    path = after or before
    assert path
    language = detect_language(Path(path))
    if not language or (before and detect_language(Path(before)) != language):
        raise ValueError("unsupported language or language change")
    old, new = b"", b""
    left: list[Symbol] = []
    right: list[Symbol] = []
    if after:
        current = root / after
        if (
            current.resolve() != current
            or not current.is_file()
            or current.stat().st_size > MAX_BYTES
        ):
            raise ValueError("not a supported regular file")
        new = current.read_bytes()
        if reads.content_hashes_by_path([after]).get(after) != hash_source(new):
            raise ValueError("stale or unindexed file")
        right = reads.list_symbols_for_file(after)
    if before:
        spec = f"{commit}:{before}"
        if int(_git(root, "cat-file", "-s", spec)) > MAX_BYTES:
            raise ValueError("old file too large")
        old = _git(root, "cat-file", "blob", spec)
        left = list(parse_source(root / before, language, old, workspace_root=root).symbols)
    old_lines: set[int] = set()
    new_lines: set[int] = set()
    for tag, a, b, c, d in SequenceMatcher(None, old.splitlines(), new.splitlines()).get_opcodes():
        if tag != "equal":
            old_lines.update(range(a + 1, b + 1))
            new_lines.update(range(c + 1, d + 1))
    touched, unmapped_old = _touched(left, old_lines)
    changed, unmapped_new = _touched(right, new_lines)
    prior: dict[Key, list[Symbol]] = defaultdict(list)
    now: dict[Key, list[Symbol]] = defaultdict(list)
    for symbol in left:
        prior[_key(symbol)].append(symbol)
    for symbol in right:
        now[_key(symbol)].append(symbol)
    keys = touched | changed
    if before and after and before != after:
        keys.update(now)
        keys.update(prior)
    py = language == "python"
    oh, nh = (_headers(old), _headers(new)) if py else ({}, {})
    entries: list[dict[str, object]] = []
    for key in sorted(keys)[:remaining]:
        item: dict[str, object] = dict(kind=key[0], name=key[1])
        entries.append(item)
        if len(prior[key]) > 1 or len(now[key]) > 1:
            item["change"] = "ambiguous"
            continue
        prev = prior[key][0] if prior[key] else None
        cur = now[key][0] if now[key] else None
        if prev:
            item["old_line"] = prev.start_line
        if cur:
            item.update(line=cur.start_line, h=symbol_handle(cur.id))
            if cur.kind in (
                SymbolKind.FUNCTION,
                SymbolKind.METHOD,
                SymbolKind.CONSTRUCTOR,
            ) and not _test(cur):
                item["tests"] = related_tests(reads, cur)
        if not prev or not cur:
            item["change"] = "added" if cur else "deleted"
        elif key not in touched | changed:
            item["change"] = "moved"
        elif py and (prev.start_line, prev.name) in oh and (cur.start_line, cur.name) in nh:
            item["change"] = (
                "signature"
                if oh[prev.start_line, prev.name] != nh[cur.start_line, cur.name]
                else "body"
            )
        else:
            item["change"] = "modified"
    return dict(
        before=before,
        after=after,
        symbols=entries,
        unmapped_lines=[unmapped_old, unmapped_new],
        omitted=len(keys) - len(entries),
    ), len(entries)


def impact(root: Path, base: str, index: SymbolIndex) -> dict[str, object]:
    root = root.resolve()
    if _git(root, "rev-parse", "--show-prefix").strip():
        raise ValueError("Use the checkout root")
    commit = (
        _git(root, "rev-parse", "--verify", "--end-of-options", base + "^{commit}").decode().strip()
    )
    deltas = _paths(root, commit)
    results: list[dict[str, object]] = []
    remaining = MAX_CHANGES
    with index.read_session() as reads:
        for delta in deltas[:MAX_FILES]:
            if not remaining:
                break
            try:
                entry, count = _changes(root, commit, delta, reads, remaining)
                remaining -= count
            except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as exc:
                entry = dict(before=delta.before, after=delta.after, gap=str(exc))
            results.append(entry)
    return dict(
        base=commit,
        files=results,
        coverage=dict(
            scope="net checkout vs base",
            exhaustive=False,
            files_omitted=len(deltas) - len(results),
            test_rule="test-prefixed function in test path",
            max_hops=MAX_DEPTH,
            graph="current exact/scoped calls only",
            unverified="direct unique-name calls only, never traversed",
            via_fields=["caller", "file", "line", "resolution", "confidence", "usage"],
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--base", default="HEAD")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as store:
        os.environ.update(SYNAPSE_DATA_DIR=store, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        index_workspace(args.root)
        print(
            json.dumps(
                impact(args.root, args.base, SymbolIndex(db_file_path(args.root), read_only=True)),
                separators=(",", ":"),
            )
        )
