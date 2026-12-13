"""Reference reconciliation shared by indexing and watch updates."""

import hashlib
import json
import sqlite3
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from functools import cache, lru_cache
from pathlib import Path
from threading import Lock
from urllib.parse import quote

from synapse.core.config import active_ignore_matcher
from synapse.core.index import (
    INDEX_WRITER_CONTRACT_VERSION,
    SCHEMA_VERSION,
    ReadProjections,
    SymbolIndex,
)
from synapse.core.indexing.crawler import hash_source
from synapse.core.indexing.go_package import PackageFile, package_member, package_targets
from synapse.core.indexing.import_facts import ImportFacts
from synapse.core.indexing.module_calls import (
    ImportedCall,
    ModuleBindings,
    competing_module_exists,
    import_target,
)
from synapse.core.indexing.parser import (
    REFERENCE_EXTRACTOR_VERSION,
    FileScope,
    RawReference,
    build_reference_relations,
    parse_source,
)
from synapse.core.indexing.python_imports import PythonImportBatch
from synapse.core.indexing.resolution import (
    ResolutionFacts,
    ResolvedReference,
    build_resolution_facts,
)
from synapse.core.indexing.rust_modules import MAX_RUST_MODULE_BYTES, RustModule, rust_targets
from synapse.core.languages import detect_language, name_separator, resolution_languages
from synapse.core.languages.queries import PACKAGED_QUERIES
from synapse.core.models import Confidence, ResolutionMethod, SourceFile, Symbol, SymbolKind
from synapse.core.workspace import db_path

REFERENCE_FINGERPRINT_KEY = "reference_fingerprint"


def reference_extraction_fingerprint() -> str:
    """Return a digest of everything that shapes persisted reference relations.

    Covers all packaged queries (symbol queries affect enclosing-symbol attribution
    and name resolution, not just reference captures), the Python-side extractor
    version, the SQLite schema version, and the writer contract that determines
    which files contribute symbols and references.
    """
    digest = hashlib.sha256()
    digest.update(f"schema:{SCHEMA_VERSION}\n".encode())
    digest.update(f"writer:{INDEX_WRITER_CONTRACT_VERSION}\n".encode())
    digest.update(f"extractor:{REFERENCE_EXTRACTOR_VERSION}\n".encode())
    for name, content in PACKAGED_QUERIES.items():
        digest.update(f"query:{name}:{len(content)}\n".encode())
        digest.update(content)
    return digest.hexdigest()


def reference_index_is_stale(root: Path) -> bool:
    """Return whether persisted relations predate the current extraction semantics.

    Probes the index read-only: this must never create, initialize, or migrate the
    database, because it runs while a watch daemon may still own the workspace.
    """
    database_path = db_path(root)
    if not database_path.exists():
        return False
    try:
        connection = sqlite3.connect(f"file:{quote(str(database_path))}?mode=ro", uri=True)
    except sqlite3.Error:
        return True
    try:
        row = connection.execute(
            "SELECT value FROM index_meta WHERE key = ?",
            (REFERENCE_FINGERPRINT_KEY,),
        ).fetchone()
    except sqlite3.Error:
        # No index_meta table: the index predates fingerprinting entirely.
        return True
    finally:
        connection.close()
    return row is None or str(row[0]) != reference_extraction_fingerprint()


def changed_binding_names(before: Sequence[Symbol], after: Sequence[Symbol]) -> set[str]:
    """Invalidate changed bindings, widening to the file for untracked scope changes."""

    def bindings(
        symbols: Sequence[Symbol],
    ) -> dict[tuple[str, str, str | None, SymbolKind], Symbol]:
        return {(s.id, s.name, s.qualified_name, s.kind): s for s in symbols}

    old, new = bindings(before), bindings(after)
    names: set[str] = {
        symbol.name
        for key, symbol in new.items()
        if symbol.language == "csharp"
        and symbol.kind
        in (
            SymbolKind.METHOD,
            SymbolKind.CONSTRUCTOR,
            SymbolKind.FIELD,
            SymbolKind.PROPERTY,
            SymbolKind.STRUCT,
            SymbolKind.CLASS,
            SymbolKind.INTERFACE,
        )
        and key in old
        and old[key].signature != symbol.signature
    }
    for key in old.keys() ^ new.keys():
        symbol = old[key] if key in old else new[key]
        # Go tracks package changes separately. Receiver lookups have their
        # own reverse dependencies even when the changed name has no call site.
        if symbol.language in {"go", "python", "csharp"}:
            names.add(symbol.name)
            if symbol.qualified_name is not None:
                names.add(symbol.qualified_name)
            continue
        if (
            symbol.language != "typescript"
            or symbol.kind != SymbolKind.FUNCTION
            or symbol.container_id is not None
        ):
            return symbol_names(before) | symbol_names(after)
        names.add(symbol.name)
    return names


def symbol_names(symbols: Iterable[Symbol]) -> set[str]:
    """Return simple and qualified names that can affect reference resolution."""
    names: set[str] = set()
    for symbol in symbols:
        names.add(symbol.name)
        if symbol.qualified_name is not None:
            names.add(symbol.qualified_name)
    return names


def _incremental_facts(
    reads: ReadProjections,
    kinds: dict[str, str],
    names: Iterable[str] = (),
    *,
    languages: tuple[str, ...] = (),
) -> ResolutionFacts:
    """Load complete dotted-name buckets on demand within this transaction."""
    exceptions: dict[str, list[sqlite3.Row]] = {}
    for row in reads.resolution_candidates(languages=languages):
        exceptions.setdefault(row[2].rpartition(".")[2], []).append(row)
    loaded: set[str] = set()
    qualified_names: dict[str, str] = {}
    exact: dict[str, tuple[str, ...]] = {}
    suffixes: dict[str, tuple[str, ...]] = {}

    def fill(terminals: set[str]) -> None:
        if not terminals:
            return
        loaded.update(terminals)
        bucket: dict[str, str] = {}
        for symbol_id, kind, qualified in reads.resolution_candidates(
            terminals, languages=languages
        ):
            if qualified.rpartition(".")[2] in terminals:
                kinds[symbol_id] = kind
                bucket[symbol_id] = qualified
        for terminal in terminals:
            for symbol_id, kind, qualified in exceptions.pop(terminal, ()):
                kinds[symbol_id] = kind
                bucket[symbol_id] = qualified
        facts = build_resolution_facts(kinds=kinds, qualified_names=bucket)
        qualified_names.update(bucket)
        exact.update(facts.exact_qualified)
        suffixes.update(facts.suffix_index)

    def load(name: str) -> None:
        terminal = name.rpartition(".")[2]
        if terminal not in loaded:
            fill({terminal})

    # Receiver types, aliases and unedited dependents may need additional buckets.
    fill({name.rpartition(".")[2] for name in names})
    return ResolutionFacts(kinds, qualified_names, exact, suffixes, ".", load)


# Keep only the surface used by importers, never source, trees or call sites.
_imported_modules: OrderedDict[tuple[Path, str, str], ModuleBindings | None] = OrderedDict()
_module_lock = Lock()
_MODULE_CACHE_LIMIT = 256


def _imported_module(
    root: Path, target: str, source: bytes, content_hash: str
) -> ModuleBindings | None:
    key = root, target, content_hash
    with _module_lock:
        if key in _imported_modules:
            _imported_modules.move_to_end(key)
            return _imported_modules[key]

    module = parse_source(root / target, "typescript", source, workspace_root=root).scope.module
    if module is not None:
        module = replace(module, calls={}, imports={})
    if len(source) <= 512 * 1024:
        with _module_lock:
            _imported_modules[key] = module
            if len(_imported_modules) > _MODULE_CACHE_LIMIT:
                _imported_modules.popitem(last=False)
    return module


def _module_signature(target: str, module: ModuleBindings) -> str:
    """Fingerprint exported function and class bindings used by imported calls."""
    classes = [
        (
            name,
            sorted(binding.own.items()),
            sorted(binding.parent.items()) if isinstance(binding.parent, dict) else binding.parent,
        )
        for name, binding in sorted(module.methods.items())
    ]
    return hashlib.sha256(
        repr((target, sorted(module.exports.items()), classes)).encode()
    ).hexdigest()


def _prior_signature(
    target: str, module: ModuleBindings, names: set[str], previous: Sequence[Symbol]
) -> str:
    # Only names already invalidated by reference_source_files can differ.
    # An incorrect guess about which functions were exported fails the digest check.
    exports = {name: value for name, value in module.exports.items() if name not in names}
    exports.update(
        (s.name, s.id)
        for s in previous
        if s.name in names and s.kind == SymbolKind.FUNCTION and s.container_id is None
    )
    return _module_signature(target, replace(module, exports=exports))


def _reuse_module_calls(
    root: Path,
    imports: ImportFacts,
    caller: str,
    changed: set[str],
    fingerprints: Mapping[str, str],
    prior: Mapping[str, str],
    touched: set[str] | None,
    files: Mapping[str, SourceFile],
) -> bool:
    signatures = imports.values(caller, "ts:module")
    targets = imports.values(caller, "dep:path")
    if not signatures or len(signatures) != len(targets):
        return False

    def current(path: str) -> bool:
        absolute = root / path
        try:
            return (
                absolute.resolve() == absolute
                and hash_source(absolute.read_bytes()) == files[path].content_hash
            )
        except (OSError, RuntimeError):
            return False

    updated = False
    for target in targets:
        if f"missing:{target}" in signatures:
            if target in files or competing_module_exists(root, target, include_target=True):
                return False
            continue
        if target not in files or competing_module_exists(root, target):
            return False
        if target in changed:
            signature = fingerprints.get(target)
            if signature is None:
                return False
            if signature not in signatures:
                previous = prior.get(target)
                if previous is None or previous not in signatures:
                    return False
                signatures.remove(previous)
                signatures.add(signature)
                updated = True
        elif not current(target):
            return False
    if not current(caller):
        return False
    if updated:
        imports.store(caller, "ts:module", signatures, touched=touched)
    return True


def _go_bindings(member: PackageFile | None) -> set[str]:
    if member is None:
        return set()
    return {json.dumps([member.name, member.conditional, member.declarations], sort_keys=True)}


def _go_source(absolute: Path, file: SourceFile) -> bytes | None:
    try:
        if absolute.is_symlink():
            return None
        source = absolute.read_bytes()
    except OSError:
        return None
    return source if hash_source(source) == file.content_hash else None


def _updated_package(
    root: Path,
    paths: list[str],
    files: Mapping[str, SourceFile],
    scopes: Mapping[str, FileScope],
    imports: ImportFacts,
    reads: ReadProjections,
    affected: set[str],
) -> tuple[dict[str, str], dict[str, bytes]] | None:
    """Verify siblings and retain sources of affected callers for re-resolution."""
    prior: list[PackageFile] = []
    current: list[PackageFile | None] = []
    for path in paths:
        stored = imports.values(path, "go:package")
        if len(stored) != 1:
            return None
        try:
            name, conditional, declarations = json.loads(next(iter(stored)))
        except (ValueError, TypeError):
            return None
        if not (
            isinstance(name, str)
            and isinstance(conditional, bool)
            and isinstance(declarations, dict)
            and all(v is None or isinstance(v, str) for v in declarations.values())
        ):
            return None
        member = PackageFile(name, conditional, declarations)
        prior.append(member)
        current.append(scopes[path].package if path in scopes else member)

    targets = package_targets(current)
    # Build tags and secondary constants can change targets without changing a symbol ID.
    if not scopes.keys().isdisjoint(paths):
        old = package_targets(prior)
        # Reference rows store the final component of a T.Method lookup.
        changed = {
            key.rpartition(".")[2]
            for key in old.keys() | targets.keys()
            if old.get(key) != targets.get(key)
        }
        affected.update(reads.reference_source_files(changed).intersection(paths))

    sources: dict[str, bytes] = {}
    for path in paths:
        if path in scopes:
            if (root / path).is_symlink():
                return None
            continue
        source = _go_source(root / path, files[path])
        if source is None:
            return None
        if path in affected:
            sources[path] = source
    return targets, sources


def _go_packages(
    root: Path,
    files: Mapping[str, SourceFile],
    dependents: set[str],
    names: set[str],
    removed: Iterable[str],
    references: Mapping[str, Sequence[RawReference]],
    scopes: Mapping[str, FileScope],
    imports: ImportFacts,
    reads: ReadProjections,
    touched: set[str] | None,
) -> dict[str, tuple[Sequence[RawReference], FileScope]]:
    """Verify indexed siblings before relying on cached package declarations."""
    removed_dirs = {p.rpartition("/")[0] for p in removed if package_member(p.rpartition("/")[2])}
    directories = removed_dirs | {
        path.rpartition("/")[0] for path in dependents if package_member(path.rpartition("/")[2])
    }
    if not directories:
        return {}
    groups: dict[str, list[str]] = {}
    snapshots: dict[str, tuple[Sequence[RawReference], FileScope]] = {}
    for path in files:
        directory, _, name = path.rpartition("/")
        if directory in directories and package_member(name) and files[path].language == "go":
            groups.setdefault(directory, []).append(path)

    # Scoped Go invocations bind locally or through the package. Keep their
    # directories for hash checks and let changed package targets add callers back.
    candidates = {
        path
        for paths in groups.values()
        for path in paths
        if path in dependents and path not in references
    }
    if candidates and names:
        dependents.difference_update(
            candidates
            - reads.reference_source_files(names, exclude_scoped_calls=True)
            - imports.resolution_dependents(names)
        )

    packages: dict[str, dict[str, str]] = {}
    for directory, paths in groups.items():
        affected = dependents.intersection(paths)
        if directory not in removed_dirs and len(affected) < len(paths):
            updated = _updated_package(root, paths, files, scopes, imports, reads, affected)
            if updated is not None:
                packages[directory], sources = updated
                for path in sorted(affected):
                    if path in scopes:
                        snapshots[path] = references[path], scopes[path]
                        bindings = _go_bindings(scopes[path].package)
                        imports.store(path, "go:package", bindings, touched=touched)
                    else:
                        parsed = parse_source(root / path, "go", sources[path], workspace_root=root)
                        snapshots[path] = parsed.references, parsed.scope
                continue
        members: list[PackageFile | None] = []
        for path in paths:
            absolute = root / path
            if path in references and path in scopes:
                refs, scope = references[path], scopes[path]
            else:
                source = _go_source(absolute, files[path])
                if source is None:
                    members.append(None)
                    imports.store(path, "go:package", set(), touched=touched)
                    continue
                parsed = parse_source(absolute, "go", source, workspace_root=root)
                refs, scope = parsed.references, parsed.scope
            snapshots[path] = refs, scope
            member = None if absolute.is_symlink() else scope.package
            members.append(member)
            imports.store(path, "go:package", _go_bindings(member), touched=touched)
        packages[directory] = package_targets(members)
    dependents.update(snapshots)
    for path, (refs, scope) in snapshots.items():
        if not scope.package or not (scope.package.calls or scope.package.receiver_calls):
            continue
        targets = packages[path.rpartition("/")[0]]
        calls = scope.package.calls
        receivers = scope.package.receiver_calls
        snapshots[path] = (
            [
                replace(ref, usage_kind="invocation", local_target_id=target)
                if (ref.start_byte in calls or ref.start_byte in receivers)
                and (target := targets.get(receivers.get(ref.start_byte, ref.name)))
                and ref.from_symbol
                and ref.from_symbol.kind in (SymbolKind.METHOD, SymbolKind.FUNCTION)
                else ref
                for ref in refs
            ],
            scope,
        )
    return snapshots


def _track_lookups(facts: ResolutionFacts, inputs: set[str]) -> ResolutionFacts:
    """Capture successful and missing lookups without sharing state across files."""
    load = facts.load_candidates

    def record(name: str) -> None:
        inputs.add(name)
        if load is not None:
            load(name)

    return replace(facts, load_candidates=record)


def reconcile_affected_references(
    root: Path,
    index: SymbolIndex,
    connection: sqlite3.Connection,
    *,
    affected_names: Iterable[str],
    previous_symbols: Mapping[str, Sequence[Symbol]] | None = None,
    raw_references_by_file: Mapping[str, Sequence[RawReference]],
    scopes_by_file: Mapping[str, FileScope] | None = None,
    python_imports: PythonImportBatch,
    removed_paths: Iterable[str] = (),
    touched: set[str] | None = None,
    current_files: Mapping[str, SourceFile] | None = None,
) -> bool:
    """Reconcile references and report any changes outside the edited files."""
    reads = ReadProjections(connection)
    if current_files is None:
        current_files = reads.indexed_files_by_path()
    # Export and competitor changes follow the imported path. Actual declaration
    # changes still invalidate name-based fallback resolution across files.
    removed_paths = tuple(removed_paths)
    changed_modules: set[str] = set()
    if len(raw_references_by_file) < len(current_files):
        for path in (*raw_references_by_file, *removed_paths):
            for suffix in (".ts", ".tsx", ".d.ts", ".js", ".jsx"):
                if path.endswith(suffix):
                    target = path.removesuffix(suffix) + ".ts"
                    if not target.endswith(".d.ts"):
                        changed_modules.add(target)
    names = set(affected_names)
    dependent_paths = index.reference_source_files(names, connection=connection)
    imports = ImportFacts(connection)
    dependent_paths.update(imports.resolution_dependents(names))
    if dependent_paths:
        # A mixed batch may recheck extra names within its participating groups.
        # Keep path-based imports and package invalidation independent below.
        edited = {detect_language(Path(p)) for p in (*raw_references_by_file, *removed_paths)}
        if edited and None not in edited:
            allowed = {lang for key in edited if key for lang in resolution_languages(key)}
            dependent_paths = {
                path for path in dependent_paths if detect_language(Path(path)) in allowed
            }
    known_scopes = scopes_by_file or {}
    modules: dict[str, ModuleBindings | None] = {
        path: scope.module for path, scope in known_scopes.items() if path.endswith(".ts")
    }

    dependent_paths.update(raw_references_by_file)
    dependent_paths.update(python_imports.dependent_paths())
    go_snapshots = _go_packages(
        root,
        current_files,
        dependent_paths,
        names,
        removed_paths,
        raw_references_by_file,
        known_scopes,
        imports,
        reads,
        touched,
    )
    rust_changes = (p for p in (*raw_references_by_file, *removed_paths) if p.endswith(".rs"))
    if len(raw_references_by_file) < len(current_files):
        dependent_paths.update(imports.dependent_paths(("path", p) for p in rust_changes))
    callers = imports.dependent_paths(("path", target) for target in changed_modules)
    fingerprints: dict[str, str] = {}
    prior: dict[str, str] = {}
    callers.difference_update(dependent_paths)
    if callers:
        for path, module in modules.items():
            if module is not None:
                fingerprints[path] = _module_signature(path, module)
                if names and previous_symbols and path in previous_symbols:
                    prior[path] = _prior_signature(path, module, names, previous_symbols[path])
    for caller in callers:
        if not _reuse_module_calls(
            root, imports, caller, changed_modules, fingerprints, prior, touched, current_files
        ):
            dependent_paths.add(caller)
    if not dependent_paths:
        return False
    if touched is not None:
        touched.update(raw_references_by_file)
    dependents_changed = False
    pools: dict[tuple[tuple[str, ...], str], ResolutionFacts] = {}
    kinds: dict[str, str] = {}
    qualified: dict[tuple[str, ...], dict[str, str]] = {}
    preload: dict[tuple[str, ...], set[str]] = {}

    # Full builds can defer the name index. Keep their single streaming read,
    # and bound point lookups to small incremental batches.
    sparse = (
        len(dependent_paths) <= 16
        and len(dependent_paths) < len(current_files)
        and all(
            name_separator(current_files[path].language) == "."
            for path in dependent_paths
            if path in current_files
        )
    )
    if sparse:
        for path, refs in raw_references_by_file.items():
            group = resolution_languages(current_files[path].language)
            preload.setdefault(group, set()).update(
                ref.name for ref in refs if ref.local_target_id is None
            )
    else:
        for symbol_id, kind, name, language in reads.resolution_rows():
            kinds[symbol_id] = kind
            qualified.setdefault(resolution_languages(language), {})[symbol_id] = name

    lookup = lru_cache(maxsize=1024)(reads.get_symbol)
    competing: dict[str, bool] = {}

    rust_modules = {p: scope.rust for p, scope in known_scopes.items() if p.endswith(".rs")}

    rust_matcher = None

    @cache
    def rust_occupied(path: str) -> bool:
        # Watch cannot report new files hidden behind an ignore rule.
        nonlocal rust_matcher
        if rust_matcher is None:
            rust_matcher = active_ignore_matcher(root)
        return rust_matcher.ignores_relative_path(Path(path).parts) or (root / path).exists()

    @cache
    def load_rust(path: str) -> RustModule | None:
        file = current_files.get(path)
        absolute = root / path
        if not file or file.language != "rust":
            return None
        try:
            if absolute.resolve() != absolute or not absolute.is_file():
                return None
            if path in rust_modules:
                return rust_modules[path]
            with absolute.open("rb") as stream:
                source = stream.read(MAX_RUST_MODULE_BYTES + 1)
            if len(source) > MAX_RUST_MODULE_BYTES:
                return None
        except (OSError, RuntimeError):
            return None
        if hash_source(source) != file.content_hash:
            return None
        return parse_source(absolute, "rust", source, workspace_root=root).scope.rust

    def imported_target(path: str, call: ImportedCall, name: str) -> str | None:
        key = (path, call.spec)
        if key not in targets:
            targets[key] = import_target(path, call.spec, current_files, dependencies)
        target = targets[key]
        if target is None or (call.inherited and target in (path, relative_path)):
            return None
        if target not in competing:
            competing[target] = competing_module_exists(root, target)
        if competing[target]:
            return None
        if target not in modules:
            modules[target] = None
            absolute = root / target
            try:
                if absolute.resolve() != absolute:
                    return None
                source = absolute.read_bytes()
            except (OSError, RuntimeError):
                return None
            content_hash = hash_source(source)
            if content_hash == current_files[target].content_hash:
                modules[target] = _imported_module(root, target, source, content_hash)
        module = modules[target]
        if module is None:
            return None
        if target not in fingerprints:
            fingerprints[target] = _module_signature(target, module)
        signatures.add(fingerprints[target])
        if call.base is not None:
            binding = module.methods.get(call.base)
            if binding is None:
                return None
            result = binding.lookup((call.static, name), inherited=call.inherited)
            if isinstance(result, ImportedCall):
                return imported_target(target, result, name)
            return result
        return module.exports.get(name)

    for relative_path in sorted(dependent_paths):
        source_file = current_files.get(relative_path)
        if source_file is None:
            continue
        raw_references = raw_references_by_file.get(relative_path)
        scope = known_scopes.get(relative_path)
        if relative_path in go_snapshots:
            raw_references, scope = go_snapshots[relative_path]
        indexed_snapshot = True
        if raw_references is None or scope is None:
            absolute_path = root / relative_path
            source_bytes = absolute_path.read_bytes()
            if source_file.language in {"python", "typescript", "go", "rust", "c"}:
                indexed_snapshot = hash_source(source_bytes) == source_file.content_hash
            if not indexed_snapshot and source_file.language in {"go", "rust", "c"}:
                # Same-file proofs carry IDs from this parse. Wait for the caller's
                # own watch batch before replacing its indexed declarations and uses.
                continue
            parsed = parse_source(
                absolute_path,
                source_file.language,
                source_bytes,
                workspace_root=root,
            )
            raw_references = parsed.references
            scope = parsed.scope
        separator = name_separator(source_file.language)
        group = resolution_languages(source_file.language)
        key = (group, separator)
        facts = pools.get(key)
        if facts is None:
            if sparse:
                facts = _incremental_facts(reads, kinds, preload.get(group, ()), languages=group)
            else:
                facts = build_resolution_facts(
                    kinds=kinds, qualified_names=qualified.get(group, {}), separator=separator
                )
            pools[key] = facts
        resolved_calls: dict[tuple[int, int, str], ResolvedReference] = {}
        dependencies: set[str] = set()
        signatures: set[str] = set()
        if source_file.language == "rust":
            rust_modules[relative_path] = scope.rust
            if scope.rust and scope.rust.calls and load_rust(relative_path):
                rust_ids = rust_targets(
                    relative_path, rust_occupied, scope.rust, load_rust, dependencies
                )
                raw_references = [
                    replace(ref, usage_kind="invocation", local_target_id=target_id)
                    if (target_id := rust_ids.get(ref.start_byte))
                    and ref.from_symbol
                    and ref.from_symbol.start_byte == scope.rust.calls[ref.start_byte][0]
                    else ref
                    for ref in raw_references
                ]
            imports.store(relative_path, "dep:path", dependencies, touched=touched)
        elif indexed_snapshot and source_file.language == "python":
            resolved_calls = python_imports.resolve(relative_path)
            if touched is not None:
                touched.add(relative_path)
        elif indexed_snapshot and scope.module is not None:
            module = scope.module
            modules[relative_path] = module
            targets: dict[tuple[str, str], str | None] = {}
            candidates: dict[tuple[int, int, str], str] = {}
            for ref in raw_references:
                if ref.start_byte not in module.calls:
                    continue
                call = module.calls[ref.start_byte]
                target_id = (
                    imported_target(relative_path, call, ref.name)
                    if isinstance(call, ImportedCall)
                    else call
                )
                if target_id is not None:
                    candidates[ref.start_line, ref.start_byte_col, ref.name] = target_id
            if sparse:
                # Aliases and lexical bindings may target a different name.
                kinds.update(reads.symbol_kinds_by_id(set(candidates.values()) - kinds.keys()))
            for site, target_id in candidates.items():
                if target_id in kinds:
                    resolved_calls[site] = ResolvedReference(
                        target_id, Confidence.MEDIUM, ResolutionMethod.SCOPED
                    )
        if source_file.language == "typescript":
            if indexed_snapshot:
                imports.store(relative_path, "dep:path", dependencies, touched=touched)
                # A missing import has no bindings until the target or a sibling appears.
                if signatures and len(signatures) < len(dependencies):
                    signatures.update(
                        f"missing:{target}"
                        for target in dependencies
                        if target not in current_files
                        and not competing_module_exists(root, target, include_target=True)
                    )
            # Only cache a complete set. A pending caller keeps its old paths
            # for later invalidation but cannot attest to their current bindings.
            if len(signatures) != len(dependencies):
                signatures.clear()
            imports.store(relative_path, "ts:module", signatures, touched=touched)
        lookups: set[str] = set()
        relations = build_reference_relations(
            raw_references,
            {},
            facts=_track_lookups(facts, lookups),
            scope=scope,
            resolved_calls=resolved_calls,
            lookup=lookup,
        )
        # Direct names already have a reverse index on relations.to_name.
        indirect = {key.rpartition(separator)[2] for key in lookups}
        indirect.difference_update(ref.name for ref in raw_references)
        imports.store_resolution_inputs(relative_path, indirect, touched=touched)
        rewritten = index.add_relations_for_file(relative_path, relations, connection=connection)
        if rewritten and relative_path not in raw_references_by_file:
            dependents_changed = True
            if touched is not None:
                touched.add(relative_path)
    return dependents_changed
