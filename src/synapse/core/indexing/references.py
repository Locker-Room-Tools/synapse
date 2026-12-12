"""Reference reconciliation shared by indexing and watch updates."""

import hashlib
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from itertools import chain
from pathlib import Path
from urllib.parse import quote

from synapse.core.index import (
    INDEX_WRITER_CONTRACT_VERSION,
    SCHEMA_VERSION,
    ReadProjections,
    SymbolIndex,
)
from synapse.core.indexing.crawler import hash_source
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
from synapse.core.languages import name_separator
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
    """Invalidate changed module functions, widening to the file for scope changes."""

    def bindings(
        symbols: Sequence[Symbol],
    ) -> dict[tuple[str, str, str | None, SymbolKind], Symbol]:
        return {(s.id, s.name, s.qualified_name, s.kind): s for s in symbols}

    old, new = bindings(before), bindings(after)
    names: set[str] = {
        symbol.name
        for key, symbol in new.items()
        if symbol.language == "csharp"
        and symbol.kind == SymbolKind.METHOD
        and key in old
        and old[key].signature != symbol.signature
    }
    for key in old.keys() ^ new.keys():
        symbol = old[key] if key in old else new[key]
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


def _incremental_facts(reads: ReadProjections, kinds: dict[str, str]) -> ResolutionFacts:
    """Load complete dotted-name buckets on demand within this transaction."""
    exceptions: dict[str, list[sqlite3.Row]] = {}
    for row in reads.resolution_candidates():
        exceptions.setdefault(row[2].rpartition(".")[2], []).append(row)
    loaded: set[str] = set()
    qualified_names: dict[str, str] = {}
    exact: dict[str, tuple[str, ...]] = {}
    suffixes: dict[str, tuple[str, ...]] = {}

    def load(name: str) -> None:
        terminal = name.rpartition(".")[2]
        if terminal in loaded:
            return
        loaded.add(terminal)
        bucket: dict[str, str] = {}
        for symbol_id, kind, qualified in chain(
            reads.resolution_candidates(terminal),
            exceptions.pop(terminal, ()),
        ):
            if qualified.rpartition(".")[2] == terminal:
                kinds[symbol_id] = kind
                bucket[symbol_id] = qualified
        facts = build_resolution_facts(kinds=kinds, qualified_names=bucket)
        qualified_names.update(bucket)
        exact.update(facts.exact_qualified)
        suffixes.update(facts.suffix_index)

    return ResolutionFacts(kinds, qualified_names, exact, suffixes, ".", load)


def _super_signature(target: str, module: ModuleBindings) -> str:
    """Fingerprint exactly what a caller can read through a base import."""
    classes = [
        (
            name,
            sorted(binding.own.items()),
            sorted(binding.parent.items()) if isinstance(binding.parent, dict) else binding.parent,
        )
        for name, binding in sorted(module.methods.items())
    ]
    return hashlib.sha256(repr((target, classes)).encode()).hexdigest()


def _super_inputs_unchanged(
    root: Path,
    imports: ImportFacts,
    caller: str,
    changed: set[str],
    modules: Mapping[str, ModuleBindings | None],
    files: Mapping[str, SourceFile],
) -> bool:
    signatures = imports.values(caller, "ts:super")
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

    for target in targets:
        if target not in files or competing_module_exists(root, target):
            return False
        if target in changed:
            module = modules.get(target)
            if module is None or _super_signature(target, module) not in signatures:
                return False
        elif not current(target):
            return False
    return current(caller)


def reconcile_affected_references(
    root: Path,
    index: SymbolIndex,
    connection: sqlite3.Connection,
    *,
    affected_names: Iterable[str],
    raw_references_by_file: Mapping[str, Sequence[RawReference]],
    scopes_by_file: Mapping[str, FileScope] | None = None,
    python_imports: PythonImportBatch,
    removed_paths: Iterable[str] = (),
    touched: set[str] | None = None,
) -> bool:
    """Reconcile references and report any changes outside the edited files."""
    current_files = {
        source_file.path: source_file
        for source_file in index.list_indexed_files(connection=connection)
    }
    names = set(affected_names)
    reads = ReadProjections(connection)
    # A removed export or competing file can change a binding without any
    # declaration IDs changing. Named imports always retain the original name.
    changed_modules: set[str] = set()
    if len(raw_references_by_file) < len(current_files):
        for path in (*raw_references_by_file, *removed_paths):
            for suffix in (".ts", ".tsx", ".d.ts", ".js", ".jsx"):
                if path.endswith(suffix):
                    target = path.removesuffix(suffix) + ".ts"
                    if not target.endswith(".d.ts"):
                        changed_modules.add(target)
    for target in changed_modules.intersection(current_files):
        for symbol in index.list_symbols_for_file(target, connection=connection):
            if symbol.kind == SymbolKind.FUNCTION and symbol.container_id is None:
                names.add(symbol.name)
    dependent_paths = index.reference_source_files(names, connection=connection)
    imports = ImportFacts(connection)
    known_scopes = scopes_by_file or {}
    modules: dict[str, ModuleBindings | None] = {
        path: scope.module for path, scope in known_scopes.items() if path.endswith(".ts")
    }

    dependent_paths.update(raw_references_by_file)
    dependent_paths.update(python_imports.dependent_paths())
    callers = imports.dependent_paths(("path", target) for target in changed_modules)
    for caller in callers - dependent_paths:
        if not _super_inputs_unchanged(
            root, imports, caller, changed_modules, modules, current_files
        ):
            dependent_paths.add(caller)
    if not dependent_paths:
        return False
    if touched is not None:
        touched.update(raw_references_by_file)
    dependents_changed = False
    # One facts table per language separator, shared by every file in the batch.
    facts_by_separator: dict[str, ResolutionFacts] = {}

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
        kinds: dict[str, str] = {}
        qualified_names: dict[str, str] = {}
        facts_by_separator["."] = _incremental_facts(reads, kinds)
    else:
        kinds, qualified_names = index.symbol_resolution_facts(connection=connection)

    lookup = lru_cache(maxsize=1024)(reads.get_symbol)
    competing: dict[str, bool] = {}
    fingerprints: dict[str, str] = {}

    def imported_target(path: str, call: ImportedCall, name: str) -> str | None:
        # A super call records its dependency even when a bare call used the same import.
        key = (path, call.spec, call.base is not None)
        if key not in targets:
            targets[key] = import_target(
                path, call.spec, current_files, dependencies if call.base is not None else None
            )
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
            if hash_source(source) == current_files[target].content_hash:
                modules[target] = parse_source(
                    absolute, "typescript", source, workspace_root=root
                ).scope.module
        module = modules[target]
        if module is None:
            return None
        if call.base is not None:
            if target not in fingerprints:
                fingerprints[target] = _super_signature(target, module)
            signatures.add(fingerprints[target])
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
        facts = facts_by_separator.get(separator)
        if facts is None:
            facts = build_resolution_facts(
                kinds=kinds,
                qualified_names=qualified_names,
                separator=separator,
            )
            facts_by_separator[separator] = facts
        resolved_calls: dict[tuple[int, int, str], ResolvedReference] = {}
        dependencies: set[str] = set()
        signatures: set[str] = set()
        if indexed_snapshot and source_file.language == "python":
            resolved_calls = python_imports.resolve(relative_path)
            if touched is not None:
                touched.add(relative_path)
        elif indexed_snapshot and scope.module is not None:
            module = scope.module
            modules[relative_path] = module
            targets: dict[tuple[str, str, bool], str | None] = {}
            for ref in raw_references:
                if ref.start_byte not in module.calls:
                    continue
                call = module.calls[ref.start_byte]
                target_id = (
                    imported_target(relative_path, call, ref.name)
                    if isinstance(call, ImportedCall)
                    else call
                )
                # An alias or lexical call can resolve by ID before any name lookup.
                if (
                    target_id is not None
                    and sparse
                    and target_id not in kinds
                    and (declaration := reads.get_symbol(target_id))
                ):
                    kinds[target_id] = declaration.kind
                if target_id is not None and target_id in kinds:
                    resolved_calls[ref.start_line, ref.start_byte_col, ref.name] = (
                        ResolvedReference(target_id, Confidence.MEDIUM, ResolutionMethod.SCOPED)
                    )
        if source_file.language == "typescript":
            if indexed_snapshot:
                imports.store(relative_path, "dep:path", dependencies, touched=touched)
            # Only cache a complete set. A pending caller keeps its old paths
            # for later invalidation but cannot attest to their current bindings.
            if len(signatures) != len(dependencies):
                signatures.clear()
            imports.store(relative_path, "ts:super", signatures, touched=touched)
        rewritten = index.add_relations_for_file(
            relative_path,
            build_reference_relations(
                raw_references,
                {},  # The fallback name index is only used without structural facts.
                facts=facts,
                scope=scope,
                resolved_calls=resolved_calls,
                lookup=lookup,
            ),
            connection=connection,
        )
        if rewritten and relative_path not in raw_references_by_file:
            dependents_changed = True
            if touched is not None:
                touched.add(relative_path)
    return dependents_changed
