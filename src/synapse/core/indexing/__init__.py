"""Indexing pipeline: crawl, hash, parse, and reconcile references."""

from synapse.core.indexing.crawler import (
    hash_file,
    hash_source,
    iter_source_entries,
    iter_source_files,
)
from synapse.core.indexing.module_calls import competing_module_exists, import_target
from synapse.core.indexing.parser import (
    FileScope,
    ParsedSource,
    RawReference,
    TypeBinding,
    build_reference_relations,
    build_relations,
    captures_owner_name,
    extract_references,
    parse_file,
    parse_source,
)
from synapse.core.indexing.pipeline import IndexStats, index_source_file, index_workspace
from synapse.core.indexing.python_imports import PythonImportBatch
from synapse.core.indexing.references import (
    REFERENCE_FINGERPRINT_KEY,
    changed_binding_names,
    reconcile_affected_references,
    reference_extraction_fingerprint,
    reference_index_is_stale,
    symbol_names,
)
from synapse.core.indexing.registrations import RegistrationModule, registration_module
from synapse.core.indexing.resolution import (
    ResolutionFacts,
    ResolvedReference,
    build_resolution_facts,
    resolve_reference,
)
from synapse.core.indexing.worktrees import (
    copy_workspace_seed,
    prepare_seed_stamp,
    publish_seed_stamp,
)

__all__ = [
    "REFERENCE_FINGERPRINT_KEY",
    "FileScope",
    "IndexStats",
    "ParsedSource",
    "PythonImportBatch",
    "RawReference",
    "RegistrationModule",
    "ResolutionFacts",
    "ResolvedReference",
    "TypeBinding",
    "captures_owner_name",
    "changed_binding_names",
    "build_reference_relations",
    "build_resolution_facts",
    "build_relations",
    "competing_module_exists",
    "copy_workspace_seed",
    "extract_references",
    "hash_file",
    "hash_source",
    "import_target",
    "index_source_file",
    "index_workspace",
    "iter_source_entries",
    "iter_source_files",
    "parse_file",
    "parse_source",
    "prepare_seed_stamp",
    "publish_seed_stamp",
    "reconcile_affected_references",
    "reference_extraction_fingerprint",
    "reference_index_is_stale",
    "registration_module",
    "resolve_reference",
    "symbol_names",
]
