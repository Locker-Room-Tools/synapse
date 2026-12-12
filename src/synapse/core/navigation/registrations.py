"""Bounded navigation from a TypeScript service token to candidate implementations."""

import os
import posixpath
import re
from collections import Counter
from pathlib import Path

from synapse.core.index import ReadProjections, hash_source, is_symbol_handle, symbol_handle
from synapse.core.indexing import (
    RegistrationModule,
    competing_module_exists,
    import_target,
    registration_module,
)
from synapse.core.languages import GrammarNotInstalledError, get_installed_language
from synapse.core.models import Symbol, SymbolKind
from synapse.core.navigation.budget import DropStep, enforce_budget
from synapse.core.navigation.preview import MAX_FILE_BYTES, read_bounded_source

_MAX_ROWS = 1024
_MAX_BYTES = 8 * 1024 * 1024
_MAX_MODULES = 32
_MAX_RESULTS = 12


class _Probe:
    def __init__(self, reads: ReadProjections, root: Path) -> None:
        self.reads = reads
        self.root = root
        self.grammar = get_installed_language("typescript")
        self.modules: dict[str, RegistrationModule | None] = {}
        self.skipped: Counter[str] = Counter()
        self.remaining = _MAX_BYTES
        self.scanned = 0

    def load(
        self, path: str, *, contains: re.Pattern[bytes] | None = None
    ) -> RegistrationModule | None:
        if path in self.modules:
            return self.modules[path]
        if len(self.modules) >= _MAX_MODULES or self.remaining <= 0:
            self.skipped["limit"] += 1
            return None
        self.modules[path] = None
        try:
            data = read_bounded_source(
                self.root, Path(path), min(MAX_FILE_BYTES, self.remaining - 1)
            )
        except (ValueError, OSError):
            self.skipped["unavailable"] += 1
            return None
        self.remaining -= len(data)
        if self.remaining == 0 or len(data) > MAX_FILE_BYTES:
            self.skipped["limit"] += 1
            return None
        self.scanned += 1
        if self.reads.content_hashes_by_path([path]).get(path) != hash_source(data):
            self.skipped["stale"] += 1
            return None
        if contains is not None and not contains.search(data):
            del self.modules[path]
            return None
        try:
            data.decode()
        except UnicodeDecodeError:
            self.skipped["invalid-source"] += 1
            return None
        self.modules[path] = registration_module(
            self.grammar, data, self.reads.list_symbols_for_file(path)
        )
        if self.modules[path] is None:
            self.skipped["unsupported-module"] += 1
        return self.modules[path]

    def imported(self, path: str, module: RegistrationModule, name: str) -> str | None:
        spec = module.imports.get(name)
        if not spec:
            return None
        stem = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec[:-3]))
        paths = [stem + suffix for suffix in (".ts", ".tsx", ".js", ".jsx", ".d.ts")]
        target = import_target(path, spec, self.reads.content_hashes_by_path(paths))
        if not target or competing_module_exists(self.root, target):
            return None
        return target

    def _service_factory(self, path: str, module: RegistrationModule, name: str) -> str | None:
        """Follow at most two refinements to a direct token from the same API."""
        platform = None
        for depth in range(3):
            base = module.refinements.get(name)
            factory = "refineServiceDecorator" if base else "createDecorator"
            target = self.imported(path, module, factory)
            if not target or not ("/" + target).endswith("/instantiation/common/instantiation.ts"):
                return None
            if platform is not None and target != platform:
                return None
            platform = target
            api = self.load(platform)
            if not api or factory not in api.functions:
                return None
            if not base:
                return platform
            if depth == 2:
                return None
            if base not in module.services:
                imported = self.imported(path, module, base)
                if not imported:
                    return None
                remote = self.load(imported)
                if not remote or base not in remote.exports or base not in remote.services:
                    return None
                path, module = imported, remote
            name = base
        return None

    def _clients(self, target: str, paths: set[str]) -> set[str]:
        specs: set[str] = set()
        for path in paths:
            spec = posixpath.relpath(target[:-3] + ".js", posixpath.dirname(path))
            if not spec.startswith("../"):
                spec = "./" + spec
            specs.update((f"'{spec}'", f'"{spec}"'))
        return self.reads.files_importing(sorted(specs), paths)

    def _reexports(self, target: str, name: str) -> set[str]:
        filename = posixpath.basename(target)[:-3] + ".js"
        rows = self.reads.import_spellings(filename, limit=_MAX_ROWS + 1)
        if len(rows) > _MAX_ROWS:
            self.skipped["row-limit"] += 1
        possible = {
            path
            for path, literal in rows[:_MAX_ROWS]
            if path != target
            and path.endswith(".ts")
            and literal[1:-1].endswith(".js")
            and import_target(path, literal[1:-1], {target}) == target
        }
        exported: set[str] = set()
        for path in sorted(possible):
            module = self.load(path, contains=re.compile(rb"export\s*\{"))
            if module and name in module.reexports and self.imported(path, module, name) == target:
                exported.add(path)
        return exported

    def probe(self, anchor: Symbol) -> tuple[str, list[dict[str, object]]]:
        source = self.load(anchor.file_path)
        name = anchor.name
        if not source or name not in source.services:
            return "unsupported-token", []
        if anchor.kind == SymbolKind.INTERFACE and name not in source.interfaces:
            return "unsupported-interface", []
        service = source.services[name]
        if anchor.kind != SymbolKind.INTERFACE and anchor.id != service.id:
            return "unsupported-token", []
        factory = self._service_factory(anchor.file_path, source, name)
        if not factory:
            return "unsupported-factory", []
        registrar = posixpath.join(posixpath.dirname(factory), "extensions.ts")
        registration = self.load(registrar)
        if not registration or "registerSingleton" not in registration.functions:
            return "unsupported-registrar", []

        files = self.reads.invocation_files("registerSingleton", limit=_MAX_ROWS + 1)
        if len(files) > _MAX_ROWS:
            self.skipped["row-limit"] += 1
        paths = {p for p in files[:_MAX_ROWS] if p.endswith(".ts")}
        candidates = self._clients(anchor.file_path, paths) | {anchor.file_path}
        targets = {anchor.file_path} if name in source.exports else set()
        results = self._sites(anchor, paths & candidates, targets, factory, registrar)
        if not results and targets:
            # Search one explicit forwarding module only after a direct miss.
            forwarded = self._reexports(anchor.file_path, name)
            indirect: set[str] = set()
            for target in sorted(forwarded):
                indirect.update(self._clients(target, paths))
            if indirect:
                results = self._sites(anchor, indirect, forwarded, factory, registrar)
        return ("found" if results else "not-found"), results

    def _sites(
        self, anchor: Symbol, paths: set[str], targets: set[str], factory: str, registrar: str
    ) -> list[dict[str, object]]:
        results: list[dict[str, object]] = []
        name = anchor.name
        direct = re.compile(rb"registerSingleton\s*\(\s*" + re.escape(name.encode()) + rb"\s*,")
        for path in sorted(paths):
            module = self.load(path, contains=direct)
            if not module:
                continue
            for site in module.sites:
                if site.token != name:
                    continue
                via = None
                if path != anchor.file_path:
                    origin = self.imported(path, module, name)
                    if not origin or origin not in targets:
                        continue
                    if origin != anchor.file_path:
                        via = origin
                if self.imported(path, module, "registerSingleton") != registrar:
                    continue
                if site.descriptor:
                    wrapper = self.imported(path, module, "SyncDescriptor")
                    if not wrapper or wrapper != posixpath.join(
                        posixpath.dirname(factory), "descriptors.ts"
                    ):
                        self.skipped["descriptor"] += 1
                        continue
                    definition = self.load(wrapper)
                    if (
                        not definition
                        or "SyncDescriptor" not in definition.classes
                        or "SyncDescriptor" not in definition.exports
                    ):
                        self.skipped["descriptor"] += 1
                        continue
                impl = site.implementation
                target = module.classes.get(impl)
                if target is None:
                    imported = self.imported(path, module, impl)
                    remote = self.load(imported) if imported else None
                    if remote and impl in remote.exports:
                        target = remote.classes.get(impl)
                if target is None:
                    self.skipped["implementation"] += 1
                    continue
                if len(results) >= _MAX_RESULTS:
                    self.skipped["result-limit"] += 1
                    return results
                results.append(
                    {
                        "file": path,
                        **({"via": via} if via else {}),
                        "line": site.line,
                        **({"wrapper": "SyncDescriptor"} if site.descriptor else {}),
                        "implementation": impl,
                        "h": symbol_handle(target.id),
                        "declaration": [target.file_path, target.start_line],
                    }
                )
        return results


def inspect_registrations(reads: ReadProjections, root: Path, key: str, token_budget: int) -> str:
    symbols = (
        reads.get_symbols_by_handles([key])
        if is_symbol_handle(key)
        else reads.get_symbols_by_ids([key])
    )
    anchor = symbols.get(key)
    coverage: dict[str, object] = {
        "scope": "typescript-direct-registerSingleton",
        "exhaustive": False,
    }
    rows: list[dict[str, object]] = []
    if not anchor:
        status = "unknown-symbol"
    elif (
        os.name != "posix"
        or anchor.language != "typescript"
        or anchor.container_id
        or anchor.kind not in (SymbolKind.INTERFACE, SymbolKind.VARIABLE, SymbolKind.CONSTANT)
    ):
        status = "unsupported"
    else:
        try:
            probe = _Probe(reads, root)
            status, rows = probe.probe(anchor)
            coverage.update(files_read=probe.scanned, skipped=dict(probe.skipped))
        except GrammarNotInstalledError:
            status = "missing-grammar"

    def assemble(meta: dict[str, object]) -> dict[str, object]:
        return {
            "status": status,
            "candidates": rows,
            "coverage": coverage,
            "payload_complete": meta["complete"] and not coverage.get("skipped"),
            "budget": meta,
        }

    def minimal(meta: dict[str, object]) -> dict[str, object]:
        meta["complete"] = False
        return {
            "status": "over-budget",
            "coverage": coverage,
            "payload_complete": False,
            "budget": meta,
        }

    def drop() -> bool:
        if len(rows) <= 1:
            return False
        rows.pop()
        return True

    return enforce_budget(
        assemble, [DropStep("candidate", drop) for _ in rows], minimal, token_budget=token_budget
    )
