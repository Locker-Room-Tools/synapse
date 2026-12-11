"""Bounded declaration evidence from source while the workspace index is building."""

import os
import re
import stat
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

from synapse.core.index import is_generated_path, is_test_path, symbol_handle
from synapse.core.indexing import iter_source_files, parse_source
from synapse.core.languages import GrammarNotInstalledError, detect_language
from synapse.core.models import Symbol, SymbolKind
from synapse.core.navigation.budget import (
    ORIENT_DEFAULT_TOKEN_BUDGET,
    ORIENT_MIN_TOKEN_BUDGET,
    DropStep,
    clamp,
    enforce_budget,
)
from synapse.core.navigation.orient import (
    MAX_FILE_MATCHES,
    MAX_MATCHES,
    MAX_TERMS,
    OrientRequest,
    _best_declaration,
    _normalized_scope,
)
from synapse.core.navigation.render import FileTable

MAX_FILE_BYTES = 256 * 1024
MAX_SCAN_BYTES = 64 * 1024 * 1024
MAX_CANDIDATES = 32_768
MAX_SCAN_FILES = 8_192
MAX_PARSE_FILES = 24
MAX_SOURCE_LINES = 6
MAX_SOURCE_CHARS = 600
MAX_PREFILTER_NAME_CHARS = 512


@dataclass(frozen=True, slots=True)
class _Candidate:
    path: Path
    priority: int
    term: str = ""

    def rank(self) -> tuple[int, bool, bool, bool, str]:
        path = self.path.as_posix()
        return (
            self.priority,
            is_test_path(path),
            is_generated_path(path),
            not path.startswith("src/"),
            path,
        )


@dataclass(frozen=True, slots=True)
class _Match:
    symbol: Symbol
    candidate: _Candidate
    term: str
    exact: bool
    source: dict[str, object]

    def rank(self) -> tuple[bool, bool, bool, int, bool, str, int, str]:
        priority, test, generated, outside_src, path = self.candidate.rank()
        return (
            test,
            generated,
            not self.exact,
            priority,
            outside_src,
            path,
            self.symbol.start_line,
            self.symbol.id,
        )


@dataclass(slots=True)
class _Scan:
    stop: str = "candidate-list-exhausted"
    discovered_files: int = 0
    candidate_capped: bool = False
    scanned_files: int = 0
    bytes_read: int = 0
    parsed_files: int = 0
    unavailable_files: int = 0
    oversized_files: int = 0
    stale_files: int = 0
    unavailable_grammars: set[str] = field(default_factory=set)
    discovered_matches: int = 0
    matches: list[_Match] = field(default_factory=list)
    files: list[tuple[_Candidate, int]] = field(default_factory=list)
    found_terms: set[str] = field(default_factory=set)
    production_terms: set[str] = field(default_factory=set)


def read_bounded_source(root: Path, path: Path, limit: int = MAX_FILE_BYTES) -> bytes:
    """Read at most limit + 1 bytes from a regular file beneath root without following links."""
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise OSError("preview requires a workspace-relative source path")
    flags = os.O_RDONLY | os.O_NOFOLLOW
    directory = os.open(root, flags | os.O_DIRECTORY)
    try:
        for part in path.parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        descriptor = os.open(path.name, flags | os.O_NONBLOCK, dir_fd=directory)
    finally:
        os.close(directory)
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError("preview requires a regular source file")
        return stream.read(limit + 1)


def _path_candidate(path: Path, terms: dict[str, str]) -> _Candidate:
    relative = path.as_posix()
    folded_path = relative.casefold()
    filename = path.name.casefold()
    stem = path.stem.casefold()
    package_stem = path.parent.name.casefold() if stem == "__init__" else ""
    best = _Candidate(path, 4)
    for term, path_term in terms.items():
        if relative == path_term:
            return _Candidate(path, 0, term)
        literal = path_term.casefold()
        if filename == literal or folded_path == literal or folded_path.endswith(f"/{literal}"):
            priority = 1
        elif literal in {stem, package_stem} and literal:
            priority = 2
        elif ("/" in literal or "." in literal) and literal in folded_path:
            priority = 3
        else:
            continue
        if priority < best.priority:
            best = _Candidate(path, priority, term)
    return best


def _read(root: Path, path: Path, scan: _Scan) -> bytes | None:
    remaining = MAX_SCAN_BYTES - scan.bytes_read
    if remaining <= 0:
        scan.stop = "byte-limit"
        return None
    limit = min(MAX_FILE_BYTES, remaining - 1)
    try:
        data = read_bounded_source(root, path, limit)
    except OSError:
        scan.unavailable_files += 1
        return None
    scan.bytes_read += len(data)
    if len(data) > limit:
        if limit < MAX_FILE_BYTES:
            scan.stop = "byte-limit"
        else:
            scan.oversized_files += 1
        return None
    return data


def _source_window(symbol: Symbol, lines: list[bytes]) -> dict[str, object]:
    first = symbol.start_line
    last = min(symbol.end_line, first + MAX_SOURCE_LINES - 1, len(lines))
    window = b"\n".join(line.removesuffix(b"\r") for line in lines[first - 1 : last])
    text = window.decode("utf-8", errors="replace")
    prefix = text[:MAX_SOURCE_CHARS]
    return {
        "lines": [first, first + prefix.count("\n")],
        "text": prefix,
        "truncated": last < symbol.end_line or prefix != text,
    }


def _parse(root: Path, candidate: _Candidate, data: bytes, terms: set[str], scan: _Scan) -> None:
    path = root / candidate.path
    language = detect_language(path)
    if language is None or language in scan.unavailable_grammars:
        return
    if scan.parsed_files >= MAX_PARSE_FILES:
        scan.stop = "parse-limit"
        return
    try:
        parsed = parse_source(path, language, data, workspace_root=root)
    except GrammarNotInstalledError:
        scan.unavailable_grammars.add(language)
        return
    scan.parsed_files += 1

    declarations = [symbol for symbol in parsed.symbols if symbol.kind is not SymbolKind.IMPORT]
    exact: dict[str, tuple[Symbol, str]] = {}
    for symbol in declarations:
        if symbol.name in terms:
            exact[symbol.id] = (symbol, symbol.name)
        if symbol.qualified_name in terms:
            exact[symbol.id] = (symbol, symbol.qualified_name)
    if not exact and not candidate.term:
        return

    current = _read(root, candidate.path, scan)
    if current != data:
        if current is not None:
            scan.stale_files += 1
        return
    proved = {symbol.name for symbol, _ in exact.values() if symbol.name in terms}
    proved.update(term for _, term in exact.values())
    scan.found_terms.update(proved)
    if candidate.term:
        scan.files.append((candidate, len(declarations)))
        scan.found_terms.add(candidate.term)
        if candidate.priority <= 1:
            proved.add(candidate.term)
    path_name = candidate.path.as_posix()
    if not is_test_path(path_name) and not is_generated_path(path_name):
        scan.production_terms.update(proved)
    lines = data.split(b"\n")
    scan.discovered_matches += len(exact)
    first_matches = sorted(exact.values(), key=lambda item: (item[0].start_line, item[0].id))
    for symbol, term in first_matches[:MAX_MATCHES]:
        scan.matches.append(_Match(symbol, candidate, term, True, _source_window(symbol, lines)))
    if not exact and candidate.term:
        best = _best_declaration(declarations)
        if best is not None:
            scan.discovered_matches += 1
            scan.matches.append(
                _Match(best, candidate, candidate.term, False, _source_window(best, lines))
            )


def _scan(root: Path, terms: set[str], scope: str | None) -> _Scan:
    scan = _Scan()
    if not terms:
        scan.stop = "terms-required"
        return scan
    if os.name != "posix":
        scan.stop = "unsupported-platform"
        return scan

    root = root.resolve()
    path_terms = {term: term.replace("\\", "/").removeprefix("./") for term in sorted(terms)}
    paths = (path.relative_to(root) for path in iter_source_files(root, path_scope=scope))
    candidates = [_path_candidate(path, path_terms) for path in islice(paths, MAX_CANDIDATES + 1)]
    if len(candidates) > MAX_CANDIDATES:
        candidates.pop()
        scan.stop = "candidate-limit"
        scan.candidate_capped = True
    scan.discovered_files = len(candidates)
    candidates.sort(key=_Candidate.rank)

    # shortcut: literal prefilter misses escaped spellings, widen to scoped AST parsing if needed
    names = {
        term.rsplit(".", 1)[-1]
        for term in terms
        if len(term) <= MAX_PREFILTER_NAME_CHARS and all(p.isidentifier() for p in term.split("."))
    }
    needles = tuple(name.encode() for name in sorted(names))
    literals = b"|".join(map(re.escape, needles))
    word = rb"(?<![\w$])(?:" + literals + rb")(?![\w$])"
    mentions = re.compile(word)
    # Syntax hints only order parsing work. The AST must still prove each declaration.
    declarations = re.compile(
        rb"\b(?:def|class|function|interface|enum|type|struct|record|namespace|const|let|var|fn|func|trait|object|fun)\s+"
        + word
        + rb"|"
        + word
        + rb"[ \t]*\([^()\r\n]*\)[ \t]*(?:[:{]|=>|\r?\n[ \t]*\{)"
    )
    deferred: list[_Candidate] = []
    for candidate in candidates[:MAX_SCAN_FILES]:
        scan.scanned_files += 1
        data = _read(root, candidate.path, scan)
        if data is not None:
            path_match = bool(candidate.term) and (
                candidate.priority < 3 or len(scan.files) < MAX_FILE_MATCHES
            )
            if path_match:
                _parse(root, candidate, data, terms, scan)
            elif any(needle in data for needle in needles):
                if declarations.search(data):
                    _parse(root, candidate, data, terms, scan)
                elif len(deferred) < MAX_PARSE_FILES and mentions.search(data):
                    deferred.append(candidate)
        if scan.stop in {"byte-limit", "parse-limit"}:
            break
        if terms <= scan.production_terms:
            scan.stop = "terms-covered"
            return scan
    else:
        if scan.scanned_files < scan.discovered_files:
            scan.stop = "scan-limit"
    for candidate in deferred:
        if scan.stop in {"byte-limit", "parse-limit"}:
            break
        data = _read(root, candidate.path, scan)
        if data is not None:
            _parse(root, candidate, data, terms, scan)
        if terms <= scan.production_terms:
            scan.stop = "terms-covered"
            break
    return scan


def preview_orientation(root: Path, request: OrientRequest) -> str:
    """Return bounded, partial orientation evidence without opening the workspace index."""
    if len(request.terms) > MAX_TERMS:
        msg = f"synapse_orient accepts at most {MAX_TERMS} terms, got {len(request.terms)}"
        raise ValueError(msg)
    terms = {term.strip() for term in request.terms if term.strip()}
    scan = _scan(root, terms, _normalized_scope(request.path_scope))
    ranked = sorted(scan.matches, key=_Match.rank)
    first_by_term: dict[str, str] = {}
    for match in ranked:
        first_by_term.setdefault(match.term, match.symbol.id)
    first_ids = set(first_by_term.values())
    ranked.sort(key=lambda match: (*match.rank()[:3], match.symbol.id not in first_ids))
    matches = ranked[:MAX_MATCHES]
    file_matches = sorted(
        scan.files,
        key=lambda item: (*item[0].rank()[1:3], item[0].rank()),
    )[:MAX_FILE_MATCHES]
    unmatched = sorted(terms - scan.found_terms)

    def assemble(meta: dict[str, object]) -> dict[str, object]:
        files = FileTable()
        match_entries = [
            {
                "h": symbol_handle(match.symbol.id),
                "n": match.symbol.name,
                "k": str(match.symbol.kind),
                "f": files.index(match.symbol.file_path),
                "l": match.symbol.start_line,
                "m": "exact" if match.exact else "path",
                "t": match.term,
                "src": match.source,
            }
            for match in matches
        ]
        file_entries = [
            {"f": files.index(candidate.path.as_posix()), "t": candidate.term, "d": count}
            for candidate, count in file_matches
        ]
        return {
            "files": files.paths(),
            "matches": match_entries,
            **({"file_matches": file_entries} if file_entries else {}),
            **({"unmatched_terms": unmatched} if unmatched else {}),
            "coverage": {
                "scope": "cold-preview",
                "partial": True,
                "relations": "pending",
                "stop": scan.stop,
                "discovered_files": scan.discovered_files,
                **({"candidate_capped": True} if scan.candidate_capped else {}),
                "scanned_files": scan.scanned_files,
                "parsed_files": scan.parsed_files,
                "bytes_read": scan.bytes_read,
                "unavailable_files": scan.unavailable_files,
                "oversized_files": scan.oversized_files,
                "stale_files": scan.stale_files,
                "unavailable_grammars": sorted(scan.unavailable_grammars),
                "discovered": scan.discovered_matches,
                "returned": len(matches),
                "omitted": scan.discovered_matches - len(matches),
                "files_omitted": len(scan.files) - len(file_matches),
                "retry": "Inspect handles for relations. Retry orientation for broader coverage.",
            },
            "payload_complete": bool(meta.get("complete")),
            "budget": meta,
        }

    def drop[T](items: list[T]) -> bool:
        items.pop()
        return True

    steps = [
        *[DropStep("unmatched-term", lambda: drop(unmatched)) for _ in unmatched],
        *[DropStep("file-match", lambda: drop(file_matches)) for _ in file_matches],
        *[DropStep("match", lambda: drop(matches)) for _ in matches],
    ]
    token_budget = clamp(request.token_budget, ORIENT_MIN_TOKEN_BUDGET, ORIENT_DEFAULT_TOKEN_BUDGET)
    return enforce_budget(assemble, steps, assemble, token_budget=token_budget)
