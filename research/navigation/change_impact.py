"""Offline Git-to-symbol replay with conservative reverse call witnesses."""

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import tempfile
from array import array
from collections import Counter, defaultdict, deque
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from research.navigation.review_factories import candidates
from research.navigation.review_git import MAX_RENAMES, Attributes, Git, comparison_bytes
from synapse.core.index import ReadProjections, SymbolIndex, is_test_path, symbol_handle
from synapse.core.indexing import hash_source, index_workspace, parse_source
from synapse.core.languages import detect_language, is_call_usage
from synapse.core.models import Relation, RelationKind, Symbol, SymbolKind
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET, estimate_tokens
from synapse.core.navigation.call_path import MAX_ROWS, _inside, _neighbors
from synapse.core.workspace import db_file_path

MAX_FILES = 32
MAX_DELTAS = 1024
MAX_WITNESSES = 128
MAX_CHANGES = 32
MAX_BYTES = 512 * 1024
MAX_DIRECT = 16
MAX_PATHS = 5
MAX_INDIRECT_TOKENS = 300
CALLABLES = (SymbolKind.FUNCTION, SymbolKind.METHOD, SymbolKind.CONSTRUCTOR)
MAX_NODES = 64
MAX_DEPTH = 3

type Key = tuple[str, str]
type Hop = tuple[Symbol, Relation]
type Group = tuple[str, str | None, str, str | None]
type Groups = dict[Group, int]
type Changed = tuple[Lines, Sequence[int]]
type Site = tuple[str, int | None, Group]


@dataclass(slots=True)
class Lines:
    """Share raw source across declarations and index LF boundaries only on demand."""

    data: bytes
    starts: array[int] = field(default_factory=lambda: array("I", [0]))

    def __getitem__(self, index: int) -> bytes:
        if index < 0:
            raise IndexError(index)
        while index + 1 >= len(self.starts):
            start = self.starts[-1]
            if start == len(self.data):
                raise IndexError(index)
            end = self.data.find(b"\n", start)
            self.starts.append(len(self.data) if end < 0 else end + 1)
        return self.data[self.starts[index] : self.starts[index + 1]]


@dataclass(slots=True)
class Details:
    snapshot: str = ""
    witnesses: tuple[str, ...] = ()
    sources: dict[tuple[str, str, str], dict[str, Changed]] = field(default_factory=dict)
    indirect: dict[str, list[list[Site]]] = field(default_factory=dict)
    python_sources: dict[str, bytes] | None = None


@dataclass(frozen=True)
class Delta:
    before: str | None
    after: str | None
    gap: str | None = None


def _paths(root: Path, commit: str, git: Git, conflicts: set[str]) -> list[Delta]:
    raw = git.run(
        root,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--name-status",
        "-z",
        "--find-renames",
        f"-l{MAX_RENAMES}",
        "--ignore-submodules=dirty",
        commit,
        "--",
    )
    if raw.count(b"\0") > MAX_DELTAS * 3:
        raise ValueError("Git change limit exceeded")
    parts = iter(raw.decode().split("\0")[:-1])
    result = []
    for status in parts:
        name = next(parts)
        if status.startswith("R"):
            result.append(Delta(name, next(parts)))
        elif status in {"A", "M", "D"}:
            result.append(Delta(None if status == "A" else name, None if status == "D" else name))
        else:
            result.append(Delta(name, name, f"unsupported Git status {status}"))
    if conflicts:
        for i, delta in enumerate(result):
            if delta.before in conflicts or delta.after in conflicts:
                result[i] = Delta(delta.before, delta.after, "unmerged")
                if delta.before:
                    conflicts.discard(delta.before)
                if delta.after:
                    conflicts.discard(delta.after)
        result.extend(Delta(name, name, "unmerged") for name in sorted(conflicts))
    others = git.run(root, "ls-files", "--others", "--exclude-standard", "-z")
    if len(result) + others.count(b"\0") > MAX_DELTAS:
        raise ValueError("Git change limit exceeded")
    result.extend(Delta(None, name) for name in others.decode().split("\0") if name)

    def priority(delta: Delta) -> tuple[bool, bool]:
        path = delta.after or delta.before or ""
        return (bool(delta.gap) or not detect_language(Path(path)), is_test_path(path))

    return sorted(result, key=priority)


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


def _touched(symbols: list[Symbol], lines: bytearray) -> tuple[dict[Key, Sequence[int]], int]:
    """Claim marked lines once, smallest declaration first."""
    by_key: dict[Key, Sequence[int]] = {}
    for item in sorted(symbols, key=lambda s: s.end_byte - s.start_byte):
        start, stop = item.start_line, min(item.end_line + 1, len(lines))
        first = lines.find(b"\x01", start, stop)
        if first < 0:
            continue
        end = lines.rfind(b"\x01", first, stop) + 1
        key = _key(item)
        # Duplicate keys are ambiguous. Count their lines but never project them.
        if key in by_key:
            by_key[key] = ()
        elif lines.find(b"\x00", first, end) < 0:
            by_key[key] = range(first, end)
        else:
            by_key[key] = array("I", (i for i in range(first, end) if lines[i]))
        lines[first:end] = bytes(end - first)
    return by_key, lines.count(b"\x01")


def _excerpt(lines: Lines, changed: Sequence[int]) -> dict[str, Any]:
    """The first changed run owned by this declaration, up to five complete lines."""
    start = changed[0]
    excerpt: list[str] = []
    for line in changed[:5]:
        if line != start + len(excerpt):
            break
        try:
            text = lines[line - 1].rstrip(b"\r\n").decode()
        except UnicodeDecodeError:
            return dict(gap="non-UTF-8", omitted=len(changed))
        if len(json.dumps([*excerpt, text])) > 3200:
            break
        excerpt.append(text)
    return dict(start=start, lines=excerpt, omitted=len(changed) - len(excerpt))


def _test(symbol: Symbol) -> bool:
    return (
        symbol.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD)
        and is_test_path(symbol.file_path)
        and symbol.name.lower().startswith("test")
    )


def related_tests(
    reads: ReadProjections,
    start: Symbol,
    edited: set[str],
    groups: Groups,
    details: Details | None = None,
) -> dict[str, object]:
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
        key=lambda path: (
            len(path),
            path[0][0].id not in edited,
            sum(e.resolution != "exact" for _, e in path),
            path[0][0].id,
        )
    )
    # An indirect path does not disprove a separate direct name match.
    direct = {path[0][0].id for path in hits if len(path) == 1}
    hints: dict[str, Hop] = {}
    possible = [
        e
        for e in reads.incoming_prefix(start.id, limit=MAX_ROWS)
        if e.kind is RelationKind.REFERENCES
        and e.resolution == "unique-name"
        and e.from_symbol_id
        and e.from_symbol_id not in direct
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
            hints.setdefault(caller.id, (caller, edge))

    def full_site(caller: Symbol, edge: Relation) -> Site:
        group = (edge.from_file_path, edge.resolution, edge.confidence, edge.usage_kind)
        return caller.qualified_name or caller.name, edge.start_line, group

    def site(caller: Symbol, edge: Relation) -> tuple[str, int | None, int]:
        name, line, group = full_site(caller, edge)
        return name, line, groups.setdefault(group, len(groups))

    if details is not None:
        details.indirect[symbol_handle(start.id)] = [
            [full_site(*hop) for hop in path] for path in hits if len(path) > 1
        ]

    ranked = sorted(hints.values(), key=lambda hop: hop[0].id not in edited)
    visible = hits[: max(MAX_PATHS, min(MAX_DIRECT, len(direct)))]
    return dict(
        unverified=[site(*hint) for hint in ranked[:MAX_DIRECT]],
        unverified_omitted=max(0, len(hints) - MAX_DIRECT),
        candidates=[
            dict(h=symbol_handle(path[0][0].id), via=[site(*hop) for hop in path])
            for path in visible
        ],
        omitted=len(hits) - len(visible),
        direct_omitted=max(0, len(direct) - MAX_DIRECT),
        visited=len(seen),
        limits=sorted(limits),
    )


def _changed_lines(old: bytes, new: bytes, diff: bytes) -> tuple[bytearray, bytearray]:
    """One marker per line, indexed from one. Empty sides need no Git process."""

    def markers(data: bytes) -> bytearray:
        count = data.count(b"\n") + int(bool(data) and not data.endswith(b"\n"))
        return bytearray(count + 1)

    before, after = markers(old), markers(new)
    if old == new:
        return before, after
    if not old or not new:
        for lines in (before, after):
            lines[1:] = b"\x01" * (len(lines) - 1)
        return before, after
    for header in re.finditer(rb"^@@[^\n]*", diff, re.M):
        match = re.match(rb"@@ -([0-9]+)(?:,([0-9]+))? [+]([0-9]+)(?:,([0-9]+))? @@", header[0])
        if match is None:
            raise ValueError("invalid Git hunk header")
        for index, lines in ((1, before), (3, after)):
            start, count = int(match[index]), int(match[index + 1] or 1)
            if (count and start == 0) or start + max(count - 1, 0) >= len(lines):
                raise ValueError("invalid Git hunk range")
            lines[start : start + count] = b"\x01" * count
    if 1 not in before and 1 not in after:
        raise ValueError("Git returned no hunk coordinates")
    return before, after


def _read_current(root: Path, path: str, reads: ReadProjections) -> bytes:
    current = root / path
    if current.resolve() != current or not current.is_file() or current.stat().st_size > MAX_BYTES:
        raise ValueError("not a supported regular file")
    with current.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("current file too large")
    if reads.content_hashes_by_path([path]).get(path) != hash_source(data):
        raise ValueError("stale or unindexed file")
    return data


@dataclass(slots=True)
class Comparison:
    language: str
    old: bytes
    new: bytes
    normalized: bytes


def _prepare(
    root: Path,
    blobs: dict[str, bytes],
    delta: Delta,
    reads: ReadProjections,
    checkout: "Checkout",
) -> Comparison:
    if delta.gap:
        raise ValueError(delta.gap)
    before, after = delta.before, delta.after
    path = after or before
    assert path
    attrs = checkout.attributes.get(path, {})
    if before and after and attrs != checkout.attributes.get(before, {}):
        raise ValueError("Git attributes differ across rename")
    language = detect_language(Path(path))
    if not language or (before and detect_language(Path(before)) != language):
        raise ValueError("unsupported language or language change")
    new = _read_current(root, after, reads) if after else b""
    if before and before not in blobs:
        raise ValueError("old file too large")
    old = blobs[before] if before else b""
    if b"\0" in old:
        raise ValueError("binary Git blob")
    return Comparison(language, old, new, comparison_bytes(new, attrs, checkout.autocrlf))


def _changes(
    root: Path,
    source: Comparison,
    delta: Delta,
    reads: ReadProjections,
    targets: dict[str, Symbol],
    edited: set[str],
    details: Details | None,
    skip: int,
    patch: bytes,
) -> tuple[dict[str, object], list[dict[str, object]]]:
    before, after = delta.before, delta.after
    path = after or before
    assert path
    old, new, language = source.old, source.new, source.language
    old_lines, new_lines = _changed_lines(old, source.normalized, patch)
    left = (
        list(parse_source(root / before, language, old, workspace_root=root).symbols)
        if before
        else []
    )
    right = reads.list_symbols_for_file(after) if after else []
    touched, unmapped_old = _touched(left, old_lines)
    changed, unmapped_new = _touched(right, new_lines)
    prior: dict[Key, list[Symbol]] = defaultdict(list)
    now: dict[Key, list[Symbol]] = defaultdict(list)
    for symbol in left:
        prior[_key(symbol)].append(symbol)
    for symbol in right:
        now[_key(symbol)].append(symbol)
    modified = touched.keys() | changed.keys()
    keys = modified.copy()
    if before and after and before != after:
        keys.update(now)
        keys.update(prior)
    py = language == "python"
    oh, nh = (_headers(old), _headers(new)) if py else ({}, {})
    if details is not None and details.python_sources is not None and py and after:
        details.python_sources[after] = new
    entries: list[dict[str, object]] = []
    edited.update(s.id for key in modified for s in now[key] if len(now[key]) == 1 and _test(s))
    ordered = sorted(keys, key=lambda k: (k not in modified, k[0] not in CALLABLES, k))
    if details is not None:
        old_text, new_text = Lines(old), Lines(new)
    for key in ordered[skip : skip + MAX_CHANGES]:
        item: dict[str, object] = dict(kind=key[0], name=key[1])
        entries.append(item)
        if len(prior[key]) > 1 or len(now[key]) > 1:
            item["change"] = "ambiguous"
            continue
        if details is not None and key in modified:
            sources = details.sources[path, *key] = {}
            if key in touched:
                sources["before"] = old_text, touched[key]
            if key in changed:
                sources["after"] = new_text, changed[key]
        prev = prior[key][0] if prior[key] else None
        cur = now[key][0] if now[key] else None
        if prev:
            item["old_line"] = prev.start_line
        if cur:
            handle = symbol_handle(cur.id)
            item.update(line=cur.start_line, h=handle)
            if cur.kind in CALLABLES and not _test(cur):
                targets[handle] = cur
        if not prev or not cur:
            item["change"] = "added" if cur else "deleted"
        elif key not in modified:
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
        unmapped_lines=[unmapped_old, unmapped_new],
        omitted=len(keys) - skip,
    ), entries


def _digest(state: object) -> str:
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()[:24]


def _cursor(state: str, file: int, offset: int) -> str:
    return f"{file}:{offset}:{_digest((state, file, offset))}"


def _offsets(page: str, state: str) -> dict[int, int]:
    offsets: dict[int, int] = {}
    for part in page.split(","):
        if not re.fullmatch(r"[0-9]{1,4}:[0-9]{1,6}:[a-f0-9]{24}", part):
            raise ValueError("invalid symbol cursor")
        file, offset = map(int, part.split(":")[:2])
        if len(offsets) >= MAX_FILES or file in offsets or part != _cursor(state, file, offset):
            raise ValueError("stale or invalid symbol cursor")
        offsets[file] = offset
    return offsets


class CheckoutChanged(ValueError):
    """The indexed checkout can no longer support this review."""


@dataclass(slots=True)
class Checkout:
    commit: str
    staged: str
    deltas: list[Delta]
    attributes: Attributes
    autocrlf: str
    stamps: dict[str, tuple[int, ...] | None]


def _checkout(root: Path, base: str, git: Git) -> Checkout:
    raw = git.run(
        root, "rev-parse", "--show-prefix", "--verify", "--end-of-options", base + "^{commit}"
    )
    prefix, commit = raw.decode().splitlines()
    if prefix:
        raise ValueError("Use the checkout root")
    conflicts, staged = git.check_filters(root)
    deltas = _paths(root, commit, git, conflicts)
    names = sorted({path for d in deltas for path in (d.before, d.after) if path})
    attributes = git.attributes(
        root,
        b"".join(name.encode() + b"\0" for name in names),
        "filter",
        "text",
        "eol",
        "crlf",
        "working-tree-encoding",
        "ident",
        "diff",
    )
    autocrlf = (
        git.run(root, "config", "--default", "false", "--get", "core.autocrlf").decode().strip()
    )
    stamps: dict[str, tuple[int, ...] | None] = {}
    for path in names:
        try:
            stat = (root / path).lstat()
        except (FileNotFoundError, NotADirectoryError):
            stamps[path] = None
        else:
            stamps[path] = (
                stat.st_dev,
                stat.st_ino,
                stat.st_mode,
                stat.st_size,
                stat.st_mtime_ns,
                stat.st_ctime_ns,
            )
    return Checkout(commit, staged, deltas, attributes, autocrlf, stamps)


def _file_cursor(state: str, start: int) -> str:
    return f"files:{start}:{_digest((state, 'files', start))}"


def _check_witnesses(root: Path, paths: tuple[str, ...], reads: ReadProjections) -> None:
    try:
        for path in paths:
            _read_current(root, path, reads)
    except (OSError, ValueError) as exc:
        raise CheckoutChanged("stale witness or checkout changed during review") from exc


def impact(
    root: Path,
    base: str,
    index: SymbolIndex,
    details: Details | None = None,
    *,
    page: str | None = None,
    expected_checkout: Checkout | None = None,
) -> dict[str, object]:
    root = root.resolve()
    git = Git()
    if page is not None:
        if details is None:
            raise ValueError("review cursors require review details")
        if len(page) > MAX_FILES * 37:
            raise ValueError("review cursor too long")
    checkout = _checkout(root, base, git)
    if expected_checkout is not None and checkout != expected_checkout:
        raise CheckoutChanged("checkout changed since indexing")
    commit, deltas = checkout.commit, checkout.deltas
    results: list[dict[str, object]] = []
    by_file: dict[int, list[dict[str, object]]] = {}
    targets: dict[str, Symbol] = {}
    edited: set[str] = set()
    groups: Groups = {}
    with index.read_session() as reads:
        state = ""
        if details is not None:
            state = _digest((asdict(checkout), reads.all_content_hashes()))
        start = 0
        offsets = {}
        if page is not None:
            if match := re.fullmatch(r"files:([0-9]{1,4}):[a-f0-9]{24}", page):
                start = int(match[1])
                if not 0 < start < len(deltas) or page != _file_cursor(state, start):
                    raise ValueError("stale or invalid file cursor")
            else:
                offsets = _offsets(page, state)
                if any(i >= len(deltas) for i in offsets):
                    raise ValueError("symbol cursor outside available files")
        selected = (
            sorted(offsets) if offsets else list(range(start, min(start + MAX_FILES, len(deltas))))
        )
        blobs = git.blobs(
            root,
            commit,
            [
                d.before
                for i in selected
                if not (d := deltas[i]).gap and d.before and detect_language(Path(d.before))
            ],
            MAX_BYTES,
        )
        sources = {}
        gaps = {}
        for i in selected:
            try:
                sources[i] = _prepare(root, blobs, deltas[i], reads, checkout)
            except (OSError, ValueError) as exc:
                gaps[i] = str(exc)
        patches = git.hunks({i: (s.old, s.normalized) for i, s in sources.items()})
        patches.update(gaps)
        for i in selected:
            delta = deltas[i]
            try:
                patch = patches[i]
                if isinstance(patch, str):
                    raise ValueError(patch)
                entry, by_file[i] = _changes(
                    root,
                    sources[i],
                    delta,
                    reads,
                    targets,
                    edited,
                    details,
                    offsets.get(i, 0),
                    patch,
                )
            except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as exc:
                entry = dict(before=delta.before, after=delta.after, gap=str(exc))
            results.append(entry)
        if any(not by_file.get(i) for i in offsets):
            raise ValueError("symbol cursor outside available declarations")
        # Round-robin within each tier so one large patch cannot hide later files.
        slots = sorted(
            (is_test_path(deltas[i].after or deltas[i].before or ""), rank, i)
            for i, entries in by_file.items()
            for rank in range(len(entries))
        )
        counts = Counter(i for _, _, i in slots[:MAX_CHANGES])
        for i, result in zip(selected, results, strict=True):
            if i not in by_file:
                continue
            visible = by_file[i][: counts[i]]
            result["symbols"] = visible
            total = result["omitted"]
            assert isinstance(total, int)
            result["omitted"] = total - len(visible)
            for item in visible:
                if isinstance(handle := item.get("h"), str) and (symbol := targets.get(handle)):
                    item["tests"] = related_tests(reads, symbol, edited, groups, details)
        witnesses = {group[0] for group in groups}
        if details is not None:
            witnesses.update(
                group[0]
                for paths in details.indirect.values()
                for path in paths
                for _, _, group in path
            )
        if len(witnesses) > MAX_WITNESSES:
            raise ValueError("Git review witness file limit exceeded")
        if _checkout(root, base, git) != checkout:
            raise CheckoutChanged("checkout changed during review")
        checked = tuple(
            sorted(witnesses | {current for i in by_file if (current := deltas[i].after)})
        )
        _check_witnesses(root, checked, reads)
        if details is not None:
            details.witnesses = checked
            details.snapshot = _digest((state, start, offsets, results, list(groups)))
    return dict(
        base=commit,
        **(
            dict(symbol_state=state, offsets=offsets, file_start=start)
            if details is not None
            else {}
        ),
        groups=list(groups),
        files=results,
        coverage=dict(
            scope="net checkout vs base",
            exhaustive=False,
            files_omitted=len(deltas) - len(results),
            test_rule="test-prefixed function in test path",
            max_hops=MAX_DEPTH,
            graph="current exact/scoped calls only",
            unverified="direct unique-name calls only, never traversed",
            site_fields=["caller", "line", "group"],
            group_fields=["file", "resolution", "confidence", "usage"],
        ),
    )


def compact(
    report: dict[str, Any], snapshot: str = "", *, budget: int = INSPECT_DEFAULT_TOKEN_BUDGET
) -> str:
    """Fit whole rows into one inspect-sized reply. References are zero-based."""
    files: list[list[Any]] = []
    symbols: list[list[Any]] = []
    walks: list[list[Any]] = []
    groups: list[list[Any]] = []
    coverage = dict(report["coverage"])
    coverage["files_omitted"] += len(report["files"])
    coverage.update(
        file_fields=["path_or_before_after", "symbols_omitted", "unmapped_lines", "gap"],
        symbol_fields=["file", "kind", "name", "change", "old_line", "line", "h"],
        walk_fields=[
            "symbol",
            "visited",
            "limits",
            "direct_omitted",
            "unverified_omitted",
            "indirect_omitted",
        ],
        witness_fields=["symbol", "sites"],
    )
    data: dict[str, Any] = dict(
        base=report["base"],
        files=files,
        symbols=symbols,
        walks=walks,
        groups=groups,
        direct=[],
        unverified=[],
        indirect=[],
        coverage=coverage,
    )

    state = report.get("symbol_state") if snapshot else None
    offsets = report.get("offsets", {})
    file_start = report.get("file_start", 0)
    total_files = coverage["files_omitted"]
    if file_start:
        coverage["files_skipped"] = file_start
    if snapshot:
        data["snapshot"] = snapshot

    # Each compact file row owns a prefix of its available declarations.
    # Charge resumable omissions against the same budget as source and paths.
    origins: list[tuple[int, int]] = []

    def render() -> str:
        if offsets:
            coverage["skipped"] = [offsets[i] for i, _ in origins]
        if state:
            if not offsets:
                next_file = file_start + len(files) + int("file_gap" in data)
                if next_file < total_files:
                    data["next_files"] = _file_cursor(state, next_file)
                else:
                    data.pop("next_files", None)
            cursors = {
                j: _cursor(state, i, total - row[1])
                for j, (row, (i, total)) in enumerate(zip(files, origins, strict=True))
                if row[1]
            }
            if cursors:
                data["next_symbols"] = cursors
            else:
                data.pop("next_symbols", None)
        return json.dumps(data, separators=(",", ":"))

    slots = []
    ids = sorted(offsets) if offsets else range(file_start, file_start + len(report["files"]))
    for i, entry in zip(ids, report["files"], strict=True):
        before, after = entry["before"], entry["after"]
        entries = entry.get("symbols", [])
        row = [
            after if before == after else [before, after],
            entry.get("omitted", 0) + len(entries),
            entry.get("unmapped_lines"),
            entry.get("gap"),
        ]
        files.append(row)
        origins.append((i, row[1] + offsets.get(i, 0)))
        coverage["files_omitted"] -= 1
        if estimate_tokens(render()) > budget:
            coverage["files_omitted"] += 1
            files.pop()
            origins.pop()
            if state and not offsets:
                if not files:
                    data["file_gap"] = "budget"
                break
            continue
        for rank, item in enumerate(entries):
            slots.append((is_test_path(after or before), rank, len(files) - 1, item))

    queue = []
    blocked: set[int] = set()
    for _, _, file, item in sorted(slots):
        if file in blocked:
            continue
        target = len(symbols)
        symbols.append([file, *(item.get(k) for k in coverage["symbol_fields"][1:])])
        files[file][1] -= 1
        tests = item.get("tests")
        if tests:
            paths = [hit["via"] for hit in tests["candidates"]]
            direct = [path for path in paths if len(path) == 1]
            hints = [[site] for site in tests["unverified"]]
            indirect = [path for path in paths if len(path) > 1]
            counts = [
                tests["direct_omitted"],
                tests["unverified_omitted"],
                tests["omitted"] - tests["direct_omitted"],
            ]
            walk = [target, tests["visited"], tests["limits"], *counts]
            walks.append(walk)
            batches = (direct, hints, indirect)
            for tier, batch in enumerate(batches):
                walk[3 + tier] += len(batch)
        if estimate_tokens(render()) > budget:
            if state:
                blocked.add(file)
            files[file][1] += 1
            symbols.pop()
            if tests:
                walks.pop()
            continue
        if tests:
            for tier, batch in enumerate(batches):
                for rank, path in enumerate(batch):
                    queue.append((tier, rank, target, walk, path))

    if offsets and not symbols and files:
        # A declaration that cannot fit even on its own must not loop forever.
        state = None
        data.pop("next_symbols", None)
        data["symbol_gap"] = "budget"

    # Try one witness per target before seconds. Charge new groups to their first use.
    group_ids: dict[int, int] = {}
    indirect_budget = None
    for tier, _, target, walk, path in sorted(queue):
        if tier == 2 and indirect_budget is None:
            indirect_budget = min(budget, estimate_tokens(render()) + MAX_INDIRECT_TOKENS)
        start = len(groups)
        sites = []
        for caller, line, group in path:
            if group not in group_ids:
                group_ids[group] = len(groups)
                groups.append(report["groups"][group])
            sites.append([caller, line, group_ids[group]])
        rows = data[("direct", "unverified", "indirect")[tier]]
        rows.append([target, sites])
        walk[3 + tier] -= 1
        if estimate_tokens(render()) > (indirect_budget or budget):
            walk[3 + tier] += 1
            rows.pop()
            while len(groups) > start:
                groups.pop()
                group_ids.popitem()
    return render()


def _source(projected: dict[str, Any], details: Details, target: int) -> dict[str, Changed]:
    file, kind, name, *_ = projected["symbols"][target]
    paths = projected["files"][file][0]
    path = paths if isinstance(paths, str) else paths[1] or paths[0]
    return details.sources.get((path, kind, name), {})


def _missing_paths(projected: dict[str, Any], details: Details, target: int) -> list[list[Site]]:
    missing = []
    handle = projected["symbols"][target][-1]
    shown = Counter(
        tuple((caller, line, tuple(projected["groups"][group])) for caller, line, group in sites)
        for index, sites in projected["indirect"]
        if index == target
    )
    for witness in details.indirect.get(handle, []):
        if shown[tuple(witness)]:
            shown[tuple(witness)] -= 1
            continue
        missing.append(witness)
    return missing


def _path_page(
    projected: dict[str, Any],
    details: Details,
    data: dict[str, Any],
    cursor: str | None,
    local_tables: bool,
    budget: int,
) -> str:
    """Rebuild the site table from the compact reply and the consumed path prefix."""
    rows = {r["symbol"]: r for r in data["rows"] if "indirect" in r}
    paths = [(i, path) for i in rows for path in _missing_paths(projected, details, i)]
    if not paths:
        if cursor:
            return '{"rejected":"invalid path cursor"}'
        return json.dumps(data, separators=(",", ":"))

    targets = ",".join(map(str, rows))
    state = hashlib.sha256(json.dumps([projected, paths], separators=(",", ":")).encode())

    output_mode = "local" if local_tables else "paths"

    def token(offset: int, mode: str = output_mode) -> str:
        prefix = f"{mode}:{targets}:{offset}"
        digest = state.copy()
        digest.update(prefix.encode())
        return f"{prefix}:{digest.hexdigest()[:24]}"

    start = int(cursor.split(":")[2]) if cursor else 0
    if cursor and (start >= len(paths) or cursor != token(start, cursor.split(":")[0])):
        return '{"rejected":"invalid path cursor"}'

    groups: Groups = {}
    sites: dict[Site, int] = {}
    if not local_tables:
        groups.update((tuple(group), i) for i, group in enumerate(projected["groups"]))
        for tier in ("direct", "indirect"):
            for _, witness in projected[tier]:
                for caller, line, group in witness:
                    site: Site = caller, line, tuple(projected["groups"][group])
                    sites.setdefault(site, len(sites))
    for target, path in paths[:start]:
        rows[target]["indirect_omitted"] -= 1
        if not local_tables:
            for site in path:
                groups.setdefault(site[2], len(groups))
                sites.setdefault(site, len(sites))

    data.update(site_start=len(sites), group_start=len(groups), groups=[])
    for offset, (target, path) in enumerate(paths[start:], start):
        old_groups, old_sites = len(groups), len(sites)
        for site in path:
            if site not in sites:
                sites[site] = len(sites)
                caller, line, group_key = site
                if group_key not in groups:
                    groups[group_key] = len(groups)
                    data["groups"].append(group_key)
                data["sites"].append([caller, line, groups[group_key]])
        row = rows[target]
        row["indirect"].append([sites[site] for site in path])
        row["indirect_omitted"] -= 1
        if offset + 1 < len(paths):
            data["next_paths"] = token(offset + 1)
        else:
            data.pop("next_paths", None)
        if estimate_tokens(json.dumps(data, separators=(",", ":"))) > budget:
            row["indirect"].pop()
            row["indirect_omitted"] += 1
            del data["groups"][old_groups - data["group_start"] :]
            del data["sites"][old_sites - data["site_start"] :]
            if cursor and offset == start:
                data.pop("next_paths", None)
                data["path_gap"] = "witness exceeds available budget"
            else:
                data["next_paths"] = token(offset)
            break
    return json.dumps(data, separators=(",", ":"))


def factory_hints(first: str, details: Details, snapshot: str) -> str:
    page = json.loads(first)
    if not snapshot or snapshot != details.snapshot or snapshot != page.get("snapshot"):
        return '{"rejected":"stale snapshot"}'
    if details.python_sources is None:
        return '{"rejected":"factory sources unavailable"}'
    return candidates(page, details.python_sources, snapshot)


def follow_up(first: str, details: Details, snapshot: str, target: int) -> str:
    """Recover changed lines and unseen exact/scoped witnesses for one displayed row."""
    projected = json.loads(first)
    if not snapshot or snapshot != details.snapshot or snapshot != projected.get("snapshot"):
        return '{"rejected":"stale snapshot"}'
    if not 0 <= target < len(projected["symbols"]):
        return '{"rejected":"unknown symbol row"}'
    source: dict[str, Any] = {
        side: _excerpt(*value) for side, value in _source(projected, details, target).items()
    } or {"gap": "no unique changed lines"}
    walk = next((w for w in projected["walks"] if w[0] == target), None)
    data: dict[str, Any] = dict(
        snapshot=snapshot,
        symbol=target,
        source=source,
        indirect=[],
        sites=[],
        indirect_omitted=walk[5] if walk else None,
        site_fields=["caller", "line", "file", "resolution", "confidence", "usage"],
        limits=walk[2] if walk else None,
        exhaustive=False,
    )

    site_ids: dict[Site, int] = {}
    for witness in _missing_paths(projected, details, target):
        start = len(site_ids)
        for site in witness:
            if site not in site_ids:
                site_ids[site] = len(site_ids)
                caller, line, group = site
                data["sites"].append([caller, line, *group])
        data["indirect"].append([site_ids[site] for site in witness])
        data["indirect_omitted"] -= 1
        if estimate_tokens(json.dumps(data, separators=(",", ":"))) > INSPECT_DEFAULT_TOKEN_BUDGET:
            data["indirect"].pop()
            data["indirect_omitted"] += 1
            while len(site_ids) > start:
                site_ids.popitem()
                data["sites"].pop()
    return json.dumps(data, separators=(",", ":"))


def review(
    first: str,
    details: Details,
    snapshot: str,
    selectors: list[str],
    *,
    local_tables: bool = False,
    budget: int = INSPECT_DEFAULT_TOKEN_BUDGET,
) -> str:
    """Open changed lines and paths. Resume a side with ROW:SIDE:LINE or paths with next_paths."""
    projected = json.loads(first)
    if not snapshot or snapshot != details.snapshot or snapshot != projected.get("snapshot"):
        return '{"rejected":"stale snapshot"}'
    if not 1 <= len(selectors) <= 8:
        return '{"rejected":"expected 1-8 selectors"}'
    cursor = selectors[0] if selectors[0].startswith(("paths:", "local:")) else None
    if cursor:
        if len(selectors) != 1 or not re.fullmatch(
            r"(?:paths|local):[0-9]{1,2}(?:,[0-9]{1,2}){0,7}:[0-9]{1,6}:[a-f0-9]{24}", cursor
        ):
            return '{"rejected":"invalid path cursor"}'
        selectors = cursor.split(":")[1].split(",")
        local_tables = local_tables or cursor.startswith("local:")
    rows: list[dict[str, Any]] = []
    data = dict(
        snapshot=snapshot,
        rows=rows,
        sites=[],
        exhaustive=False,
    )
    if local_tables:
        data["local_tables"] = True
    pending: list[tuple[dict[str, Any], Lines, Sequence[int]]] = []
    seen: set[tuple[int, str]] = set()
    for selector in selectors:
        parts = selector.split(":")
        try:
            target = int(parts[0])
            start = int(parts[2]) if len(parts) == 3 else 1
        except ValueError:
            return '{"rejected":"invalid selector"}'
        if len(parts) not in (1, 3) or not 0 <= target < len(projected["symbols"]) or start < 1:
            return '{"rejected":"invalid selector"}'
        row: dict[str, Any] = dict(symbol=target)
        if len(parts) == 1:
            if any(r["symbol"] == target and "indirect" in r for r in rows):
                return '{"rejected":"duplicate row"}'
            walk = next((w for w in projected["walks"] if w[0] == target), None)
            row.update(
                indirect=[],
                indirect_omitted=walk[5] if walk else None,
                limits=walk[2] if walk else None,
            )
        rows.append(row)
        if cursor:
            continue
        row["source"] = {}
        sources = _source(projected, details, target)
        if len(parts) == 3:
            side = parts[1]
            if side not in sources or start not in sources[side][1]:
                return '{"rejected":"not a changed line on this row"}'
            sources = {side: sources[side]}
        if not sources:
            row["source"]["gap"] = "no unique changed lines"
        for side, (lines, changed) in sources.items():
            if (target, side) in seen:
                return '{"rejected":"duplicate source"}'
            seen.add((target, side))
            offset = changed.index(start) if len(parts) == 3 else 0
            page: dict[str, Any] = dict(
                lines=[], skipped=offset, remaining=len(changed) - offset, next=changed[offset]
            )
            row["source"][side] = page
            pending.append((page, lines, changed))

    def render() -> str:
        return json.dumps(data, separators=(",", ":"))

    # Reserve room for table offsets and a cursor even if no path fits after source.
    reserve = 40 if any(row.get("indirect_omitted") for row in rows) else 0
    # One line per side per pass avoids starving later targets.
    while pending:
        following = []
        for page, lines, changed in pending:
            line = page["next"]
            try:
                text = lines[line - 1].decode()
            except UnicodeDecodeError:
                page["gap"] = "non-UTF-8"
                continue
            page["lines"].append([line, text])
            page["remaining"] -= 1
            page["next"] = changed[-page["remaining"]] if page["remaining"] else None
            # Reserve up to 40 JSON characters per side for a source gap.
            if estimate_tokens(render()) + reserve + 10 * len(pending) > budget:
                page["lines"].pop()
                page["remaining"] += 1
                page["next"] = line
                if not page["lines"]:
                    page["gap"] = "line exceeds available budget"
            elif page["remaining"]:
                following.append((page, lines, changed))
        pending = following
    return _path_page(projected, details, data, cursor, local_tables, budget)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--base", default="HEAD")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--factories", metavar="SNAPSHOT", help="Unverified Python factory leads")
    mode.add_argument("--compact", action="store_true", help="Fit one inspect-sized review")
    mode.add_argument(
        "--follow", nargs=2, metavar=("SNAPSHOT", "SYMBOL"), help="Open a compact row"
    )
    mode.add_argument(
        "--review",
        nargs="+",
        metavar="SELECTOR",
        help="SNAPSHOT and 1-8 ROW or ROW:SIDE:LINE selectors, or one next_paths cursor",
    )
    parser.add_argument(
        "--local-tables",
        action="store_true",
        help="Recover lost site and group tables by decoding each review page independently",
    )
    parser.add_argument(
        "--page",
        help="One next_files or comma-separated next_symbols cursors. Repeat on follow-up",
    )
    args = parser.parse_args()
    needs_details = args.compact or args.follow or args.review or args.factories is not None
    if args.page is not None and not needs_details:
        parser.error("--page requires --compact, --review, --follow or --factories")
    if args.local_tables and not args.review:
        parser.error("--local-tables requires --review")
    if args.follow:
        try:
            row = int(args.follow[1])
        except ValueError:
            parser.error("SYMBOL must be a zero-based integer")
    with tempfile.TemporaryDirectory() as store:
        os.environ.update(SYNAPSE_DATA_DIR=store, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        index_workspace(args.root)
        details = Details() if needs_details else None
        if details is not None and args.factories is not None:
            details.python_sources = {}
        index = SymbolIndex(db_file_path(args.root), read_only=True)
        try:
            report = impact(args.root, args.base, index, details, page=args.page)
        except ValueError as exc:
            parser.error(str(exc))
        if details is None:
            print(json.dumps(report, separators=(",", ":")))
        else:
            first = compact(report, details.snapshot)
            if args.factories is not None:
                print(factory_hints(first, details, args.factories))
            elif args.review:
                print(
                    review(
                        first,
                        details,
                        args.review[0],
                        args.review[1:],
                        local_tables=args.local_tables,
                    )
                )
            elif args.follow:
                print(follow_up(first, details, args.follow[0], row))
            else:
                print(first)
