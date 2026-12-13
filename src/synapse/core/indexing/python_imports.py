"""Bounded, syntax-only Python module binding evidence and incremental dependencies."""

from __future__ import annotations

import ast
import io
import json
import sqlite3
import symtable
import tokenize
import warnings
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from pathlib import PurePosixPath
from typing import NamedTuple, TypedDict, cast

from synapse.core.index import SymbolIndex
from synapse.core.indexing.import_facts import ImportFacts
from synapse.core.indexing.resolution import ResolvedReference
from synapse.core.models import Confidence, ResolutionMethod, SymbolKind

_MAX_SOURCE_BYTES = 1_000_000
_MAX_IMPORT_HOPS = 16
_DECLARATIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPED_EXPRESSIONS = (
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
    ast.TypeAlias,
)
_REFLECTIVE_NAMES = {
    "__import__",
    "eval",
    "exec",
    "globals",
    "locals",
    "vars",
    "setattr",
    "delattr",
    "import_module",
}
_REFLECTIVE_ATTRIBUTES = _REFLECTIVE_NAMES | {"__dict__", "__path__"}

type Import = ast.Import | ast.ImportFrom
type CallBinding = Import | ast.FunctionDef | ast.AsyncFunctionDef
type Declaration = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
type ModuleName = tuple[str, ...]
type CallSite = tuple[int, int, str]


class _Imported(NamedTuple):
    module: str
    level: int
    name: str
    prefix: str


class _Bindings(TypedDict):
    declarations: dict[str, tuple[int, str]]
    imports: dict[str, _Imported]
    patches: list[str]
    factories: list[str]
    decorated: dict[str, tuple[int, str]]
    names: list[str]
    blocked: bool


class _Module(NamedTuple):
    path: str
    name: ModuleName
    package: bool
    root: str
    bindings: _Bindings


def _scope_nodes(roots: Sequence[ast.AST], *, binding_headers: bool = False) -> Iterator[ast.AST]:
    stack = list(reversed(roots))
    while stack:
        node = stack.pop()
        yield node
        children = list(ast.iter_child_nodes(node))
        if isinstance(node, _DECLARATIONS):
            body = set(node.body) if binding_headers else set()
            children = [child for child in children if child not in body] if binding_headers else []
        elif isinstance(node, _SCOPED_EXPRESSIONS) and not binding_headers:
            children = []
        elif isinstance(node, ast.Lambda):
            children = [node.args]
        stack.extend(reversed(children))


def _alias_name(node: Import, alias: ast.alias) -> str:
    return alias.asname or (
        alias.name.split(".", 1)[0] if isinstance(node, ast.Import) else alias.name
    )


def _dotted(node: ast.expr) -> str:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return ".".join((node.id, *reversed(parts))) if isinstance(node, ast.Name) else ""


def _child_scope(parent: symtable.SymbolTable, node: Declaration) -> symtable.SymbolTable | None:
    matches = [
        child
        for child in parent.get_children()
        if child.get_name() == node.name and child.get_lineno() == node.lineno
    ]
    return matches[0] if len(matches) == 1 else None


def _call_sites(
    tree: ast.Module, table: symtable.SymbolTable, candidates: dict[str, CallBinding]
) -> list[CallSite]:
    calls: list[CallSite] = []
    scopes: list[tuple[list[ast.stmt], symtable.SymbolTable | None]] = [(tree.body, None)]
    for node in tree.body:
        if (
            isinstance(node, _FUNCTIONS)
            and not node.type_params
            and (scope := _child_scope(table, node)) is not None
        ):
            scopes.append((node.body, scope))
        if (
            isinstance(node, ast.ClassDef)
            and not node.type_params
            and (class_table := _child_scope(table, node)) is not None
        ):
            for member in node.body:
                if (
                    isinstance(member, _FUNCTIONS)
                    and not member.type_params
                    and (scope := _child_scope(class_table, member)) is not None
                ):
                    scopes.append((member.body, scope))

    for statements, scope in scopes:
        for call in _scope_nodes(statements):
            if not isinstance(call, ast.Call) or not (dotted := _dotted(call.func)):
                continue
            root = dotted.split(".", 1)[0]
            site = candidates.get(root)
            if site is None or (
                isinstance(site, _FUNCTIONS) and not isinstance(call.func, ast.Name)
            ):
                continue
            if scope is None:
                if (site.lineno, site.col_offset) >= (call.func.lineno, call.func.col_offset):
                    continue
            elif root not in scope.get_identifiers() or not scope.lookup(root).is_global():
                continue
            if isinstance(call.func, ast.Attribute):
                assert call.func.end_lineno is not None and call.func.end_col_offset is not None
                column = call.func.end_col_offset - len(call.func.attr.encode("utf-8")) + 1
                calls.append((call.func.end_lineno, column, dotted))
            else:
                calls.append((call.func.lineno, call.func.col_offset + 1, dotted))
    return sorted(calls)


def _mutations(path: str, imports: Sequence[Import], writes: set[str]) -> set[str]:
    mutations: set[str] = set()
    for site in imports:
        for alias in site.names:
            if _alias_name(site, alias) not in writes:
                continue
            if isinstance(site, ast.Import):
                parts = tuple(alias.name.split("."))
                mutations.update(".".join(parts[:end]) for end in range(1, len(parts) + 1))
            else:
                imported = tuple(site.module.split(".")) if site.module else ()
                if site.level == 0:
                    mutations.add(".".join((*imported, alias.name)))
                    continue
                for relative_path in {path, path.removeprefix("src/")}:
                    package = PurePosixPath(relative_path).parts[:-1]
                    if len(package) >= site.level:
                        base = package[: len(package) - site.level + 1]
                        mutations.add(".".join((*base, *imported, alias.name)))
    return mutations


def _identity_factory(node: ast.FunctionDef) -> bool:
    """Recognize a registration factory that returns its decorated function unchanged."""
    body = node.body[1:] if ast.get_docstring(node) is not None else node.body
    match body:
        case [ast.FunctionDef() as inner, ast.Return(value=ast.Name(id=name))]:
            if inner.name != name or inner.decorator_list or inner.type_params:
                return False
        case _:
            return False
    args = inner.args
    positional = args.posonlyargs + args.args
    if len(positional) != 1 or args.vararg or args.kwarg or args.kwonlyargs or args.defaults:
        return False
    last = inner.body[-1]
    if not (
        isinstance(last, ast.Return)
        and isinstance(last.value, ast.Name)
        and last.value.id == positional[0].arg
    ):
        return False
    return all(
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Call)
        and not any(
            isinstance(n, (ast.NamedExpr, ast.Yield, ast.YieldFrom)) for n in ast.walk(stmt)
        )
        for stmt in inner.body[:-1]
    )


def _patch_name(call: ast.Call, method: str) -> str | None:
    if method not in {"setattr", "delattr"} or call.keywords or not _dotted(call.func):
        return None
    size = 3 if method == "setattr" else 2
    dotted = len(call.args) == size - 1
    if not dotted and (len(call.args) != size or not _dotted(call.args[0])):
        return None
    name = call.args[0 if dotted else 1]
    if not isinstance(name, ast.Constant) or not isinstance(name.value, str):
        return None
    if dotted and "." not in name.value:
        return None
    parts = name.value.split(".") if dotted else [name.value]
    if any(
        not part.isidentifier() or part.startswith("__") or part in _REFLECTIVE_ATTRIBUTES
        for part in parts
    ):
        return None
    return parts[-1]


def _extract(path: str, source: bytes | None) -> tuple[_Bindings, list[CallSite], set[str]]:
    blocked_module = _Bindings(
        declarations={}, imports={}, patches=[], factories=[], decorated={}, names=[], blocked=True
    )
    # shortcut: large modules receive ordinary resolution, revisit after measuring parser costs.
    if source is None or len(source) > _MAX_SOURCE_BYTES:
        return blocked_module, [], set()
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(source).readline)
        # CPython reports UTF-8 byte columns. Other encodings can shift those positions.
        if encoding not in ("utf-8", "utf-8-sig"):
            return blocked_module, [], set()
        decoded = source.decode(encoding)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(decoded)
            table = symtable.symtable(decoded, "<indexed Python>", "exec")
    except (SyntaxError, UnicodeError, ValueError, RecursionError):
        return blocked_module, [], set()

    bindings: dict[str, list[ast.AST]] = defaultdict(list)
    for node in _scope_nodes(tree.body, binding_headers=True):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                name = _alias_name(node, alias)
                bindings[name].append(node)
        elif isinstance(node, _DECLARATIONS):
            bindings[node.name].append(node)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bindings[node.id].append(node)
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            bindings[node.name].append(node)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bindings[node.rest].append(node)

    blocked = "*" in bindings
    import_sites: list[Import] = []
    writes: set[str] = set()
    aliases: dict[str, set[str]] = defaultdict(set)
    mutators = {"setattr", "delattr", "builtins.setattr", "builtins.delattr"}
    calls: list[ast.Call] = []
    patches: set[str] = set()
    static_patches: set[ast.Attribute] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            import_sites.append(node)
            for alias in node.names:
                if isinstance(node, ast.Import) and alias.name == "builtins":
                    mutators.update(
                        f"{_alias_name(node, alias)}.{op}" for op in ("setattr", "delattr")
                    )
                elif (
                    isinstance(node, ast.ImportFrom)
                    and node.module == "builtins"
                    and alias.name in ("setattr", "delattr")
                ):
                    mutators.add(_alias_name(node, alias))
        elif (
            isinstance(node, (ast.Assign, ast.AnnAssign))
            and node.value is not None
            and (origin := _dotted(node.value))
        ):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    aliases[target.id].add(origin.split(".", 1)[0])
        elif isinstance(node, ast.Call) and node.args:
            if isinstance(node.args[0], (ast.Name, ast.Attribute)):
                calls.append(node)
            if isinstance(node.func, ast.Attribute) and (
                patched := _patch_name(node, node.func.attr)
            ):
                static_patches.add(node.func)
                patches.add(patched)
            elif (
                len(node.args) == 3
                and not node.keywords
                and isinstance(node.args[0], ast.Attribute)
                and _dotted(node.args[0]) == "sys.modules"
                and _dotted(node.func) == "monkeypatch.setitem"
                and isinstance(key := node.args[1], ast.Constant)
                and isinstance(key.value, str)
                and key.value.isidentifier()
                and not key.value.startswith("__")
            ):
                static_patches.add(node.args[0])
                patches.add(key.value)
        elif isinstance(node, ast.Global):
            for name in node.names:
                bindings[name].append(node)
        elif isinstance(node, ast.Name) and node.id in _REFLECTIVE_NAMES:
            blocked = True
        elif isinstance(node, ast.Attribute):
            if node not in static_patches and (
                node.attr in _REFLECTIVE_ATTRIBUTES
                or (node.attr == "modules" and _dotted(node) == "sys.modules")
            ):
                blocked = True
            if isinstance(node.ctx, (ast.Store, ast.Del)) and (chain := _dotted(node)):
                writes.add(chain.split(".", 1)[0])

    for call in calls:
        if _dotted(call.func) in mutators and (chain := _dotted(call.args[0])):
            writes.add(chain.split(".", 1)[0])

    # Follow simple aliases backwards. A cycle or repeated assignment cannot hide a write.
    pending = list(writes)
    while pending:
        for name in aliases.get(pending.pop(), set()):
            if name not in writes:
                writes.add(name)
                pending.append(name)
    mutations = _mutations(path, import_sites, writes)

    declarations: dict[str, tuple[int, str]] = {}
    imports: dict[str, _Imported] = {}
    factories: list[str] = []
    decorated: dict[str, tuple[int, str]] = {}
    call_nodes: dict[str, CallBinding] = {}
    top_level = set(tree.body)
    for name, sites in bindings.items():
        if name in writes or len(sites) != 1 or sites[0] not in top_level:
            continue
        candidate = sites[0]
        if isinstance(candidate, _DECLARATIONS) and not candidate.decorator_list:
            kind = SymbolKind.CLASS if isinstance(candidate, ast.ClassDef) else SymbolKind.FUNCTION
            declarations[name] = (candidate.lineno, str(kind))
            if isinstance(candidate, _FUNCTIONS):
                call_nodes[name] = candidate
            if isinstance(candidate, ast.FunctionDef) and _identity_factory(candidate):
                factories.append(name)
        elif isinstance(candidate, _FUNCTIONS):
            match candidate.decorator_list:
                case [ast.Call(func=ast.Name(id=factory))] if factory in imports:
                    decorated[name] = (candidate.lineno, factory)
        if isinstance(candidate, (ast.Import, ast.ImportFrom)):
            alias = next(
                alias for alias in candidate.names if _alias_name(candidate, alias) == name
            )
            if isinstance(candidate, ast.Import):
                prefix = "" if alias.asname else alias.name.partition(".")[2]
                imports[name] = _Imported(alias.name, 0, "", prefix)
            else:
                imports[name] = _Imported(candidate.module or "", candidate.level, alias.name, "")
            call_nodes[name] = candidate

    # With literal patches only unrelated from-imports remain eligible.
    if patches:
        call_nodes = {
            name: site
            for name, site in call_nodes.items()
            if isinstance(site, ast.ImportFrom) and name not in patches
        }
    facts = _Bindings(
        declarations=declarations,
        imports=imports,
        names=sorted(bindings.keys() | writes),
        patches=sorted(patches),
        factories=factories,
        decorated=decorated,
        blocked=blocked or bool(patches),
    )
    return (
        facts,
        [] if blocked or not call_nodes else _call_sites(tree, table, call_nodes),
        mutations,
    )


class PythonImportBatch:
    """Maintain Python module binding evidence and its inputs in the index write transaction."""

    def __init__(self, index: SymbolIndex, connection: sqlite3.Connection) -> None:
        self.index = index
        self.connection = connection
        self._facts = ImportFacts(connection)
        self.changed: set[tuple[str, str]] = set()
        self._modules: dict[str, _Bindings | None] = {}
        self._targets: dict[str, dict[tuple[int, str, str], list[str]]] = {}
        self._mutated: dict[str, bool] = {}

    def record(self, path: str, source: bytes | None) -> None:
        bindings, call_sites, mutations = _extract(path, source)
        facts = {json.dumps(bindings, sort_keys=True, separators=(",", ":"))}
        if self._facts.values(path, "bindings") != facts:
            self.changed.add(("path", path))
            self._facts.store(path, "bindings", facts)
        old_mutations = self._facts.values(path, "mutation")
        if old_mutations != mutations:
            self.changed.update(("mutated", name) for name in old_mutations ^ mutations)
            self._facts.store(path, "mutation", mutations)
        calls = {json.dumps(call_sites, separators=(",", ":"))} if call_sites else set()
        self._facts.store(path, "calls", calls)

    def remove(self, paths: Iterable[str]) -> None:
        for path in paths:
            if path.endswith(".py"):
                self.changed.add(("path", path))
                self.changed.update(
                    ("mutated", name) for name in self._facts.values(path, "mutation")
                )

    def dependent_paths(self) -> set[str]:
        return self._facts.dependent_paths(self.changed)

    def _bindings(self, path: str) -> _Bindings | None:
        if path not in self._modules:
            stored = self._facts.values(path, "bindings")
            self._modules[path] = (
                cast(_Bindings, json.loads(next(iter(stored)))) if stored else None
            )
        return self._modules[path]

    def _candidates(
        self,
        stem: str,
        dependencies: set[tuple[str, str]],
    ) -> list[tuple[str, _Bindings, bool]]:
        paths = ((f"{stem}.py", False), (f"{stem}/__init__.py", True))
        dependencies.update(("path", path) for path, _ in paths)
        return [
            (path, bindings, package)
            for path, package in paths
            if (bindings := self._bindings(path)) is not None
        ]

    def _resolve_module(
        self, name: ModuleName, roots: tuple[str, ...], dependencies: set[tuple[str, str]]
    ) -> _Module | None:
        candidates = [
            (root, path, bindings, package)
            for root in roots
            for path, bindings, package in self._candidates(root + name[0], dependencies)
        ]
        if len(candidates) != 1:
            return None
        root, path, bindings, package = candidates[0]
        for depth in range(1, len(name)):
            if (
                not package
                or bindings["blocked"]
                or name[depth] in bindings["names"]
                or self._is_mutated(name[:depth], dependencies)
            ):
                return None
            children = self._candidates(root + "/".join(name[: depth + 1]), dependencies)
            if len(children) != 1:
                return None
            path, bindings, package = children[0]
        return _Module(path, name, package, root, bindings)

    def _is_mutated(self, name: ModuleName, dependencies: set[tuple[str, str]]) -> bool:
        module = ".".join(name)
        dependencies.add(("mutated", module))
        if module not in self._mutated:
            self._mutated[module] = (
                self.connection.execute(
                    "SELECT 1 FROM python_import_facts WHERE kind = 'mutation' AND value = ? "
                    "AND kind IN ('dep:path', 'dep:mutated', 'mutation') LIMIT 1",
                    (module,),
                ).fetchone()
                is not None
            )
        return self._mutated[module]

    def _has_submodule(self, owner: _Module, name: str, dependencies: set[tuple[str, str]]) -> bool:
        if not owner.package:
            return False
        parent = owner.path.removesuffix("__init__.py")
        return bool(self._candidates(f"{parent}{name}", dependencies))

    def _follow(
        self,
        owner: _Module,
        binding: _Imported,
        suffix: ModuleName,
        dependencies: set[tuple[str, str]],
        seen: frozenset[str],
        patches: frozenset[str],
    ) -> tuple[str, int, str, str] | None:
        prefix = tuple(binding.prefix.split(".")) if binding.prefix else ()
        if suffix[: len(prefix)] != prefix or len(seen) == _MAX_IMPORT_HOPS:
            return None
        chain = ((binding.name,) if binding.name else ()) + suffix[len(prefix) :]
        if not chain:
            return None
        name = tuple(binding.module.split(".")) if binding.module else ()
        roots: tuple[str, ...] = ("", "src/")
        if binding.level:
            package = owner.name if owner.package else owner.name[:-1]
            if len(package) < binding.level:
                return None
            roots = (owner.root,)
            caller_package = self._resolve_module(package, roots, dependencies)
            if (
                caller_package is None
                or not caller_package.package
                or caller_package.bindings["blocked"]
            ):
                return None
            name = package[: len(package) - binding.level + 1] + name
        if patches and (binding.name in patches or patches.intersection(name + suffix)):
            return None
        target = self._resolve_module(name, roots, dependencies)
        if (
            target is not None
            and binding.name
            and len(suffix) == 1
            and self._has_submodule(target, binding.name, dependencies)
        ):
            # Implicit or dynamic package attributes can hide an indexed child.
            if (
                target.path in seen
                or binding.name.startswith("__")
                or "__getattr__" in target.bindings["names"]
            ):
                return None
            target = self._resolve_module((*name, binding.name), roots, dependencies)
            chain = suffix
        elif patches and suffix:
            return None
        if (
            target is None
            or target.path == owner.path
            or target.path in seen
            or target.bindings["blocked"]
            or self._is_mutated(target.name, dependencies)
        ):
            return None
        first = chain[0]
        if self._has_submodule(target, first, dependencies):
            return None
        if (
            len(chain) == 1
            and (declaration := target.bindings["declarations"].get(first)) is not None
        ):
            line, kind = declaration
            return target.path, line, first, kind
        if len(chain) == 1 and (decorated := target.bindings["decorated"].get(first)):
            line, factory = decorated
            if factory in patches:
                return None
            imported = target.bindings["imports"][factory]
            found = self._follow(
                target, _Imported(*imported), (), dependencies, seen | {owner.path}, patches
            )
            if found is not None:
                module = self._bindings(found[0])
                if module and found[2] in module["factories"]:
                    return target.path, line, first, str(SymbolKind.FUNCTION)
            return None
        if patches:
            return None
        if (next_binding := target.bindings["imports"].get(first)) is not None:
            return self._follow(
                target,
                _Imported(*next_binding),
                chain[1:],
                dependencies,
                seen | {owner.path},
                patches,
            )
        return None

    def _symbol_id(self, target: tuple[str, int, str, str]) -> str | None:
        file_path, line, name, kind = target
        if file_path not in self._targets:
            declarations: dict[tuple[int, str, str], list[str]] = defaultdict(list)
            for symbol in self.index.list_symbols_for_file(file_path, connection=self.connection):
                if symbol.container_id is None and symbol.kind in (
                    SymbolKind.FUNCTION,
                    SymbolKind.CLASS,
                ):
                    declarations[(symbol.start_line, symbol.name, str(symbol.kind))].append(
                        symbol.id
                    )
            self._targets[file_path] = declarations
        candidates = self._targets[file_path].get((line, name, kind), [])
        return candidates[0] if len(candidates) == 1 else None

    def resolve(self, path: str) -> dict[CallSite, ResolvedReference]:
        calls = self._facts.values(path, "calls")
        dependencies: set[tuple[str, str]] = set()
        resolutions: dict[CallSite, ResolvedReference] = {}
        if calls:
            sites = cast(list[CallSite], json.loads(next(iter(calls))))
            bindings = self._bindings(path)
            assert bindings is not None
            root = ""
            if path.startswith("src/"):
                dependencies.add(("path", "src/__init__.py"))
                if self._bindings("src/__init__.py") is None:
                    root = "src/"
            local = PurePosixPath(path.removeprefix(root))
            package = local.stem == "__init__"
            name = local.parts[:-1] if package else (*local.parts[:-1], local.stem)
            owner = _Module(path, name, package, root, bindings)
            patches = frozenset(bindings["patches"])
            for line, column, dotted in sites:
                first, *suffix = dotted.split(".")
                if imported := bindings["imports"].get(first):
                    target = self._follow(
                        owner,
                        _Imported(*imported),
                        tuple(suffix),
                        dependencies,
                        frozenset(),
                        patches,
                    )
                else:
                    if self._is_mutated(name, dependencies) or self._has_submodule(
                        owner, first, dependencies
                    ):
                        continue
                    line_number, kind = bindings["declarations"][first]
                    target = (path, line_number, first, kind)
                if target is not None and (symbol_id := self._symbol_id(target)) is not None:
                    resolutions[(line, column, dotted)] = ResolvedReference(
                        symbol_id, Confidence.MEDIUM, ResolutionMethod.SCOPED
                    )
        for kind in ("path", "mutated"):
            self._facts.store(
                path,
                f"dep:{kind}",
                {value for dep_kind, value in dependencies if dep_kind == kind},
            )
        return resolutions
