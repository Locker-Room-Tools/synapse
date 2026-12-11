"""Compare conservative local Python import evidence with a Synapse index."""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import sqlite3
import symtable
import tokenize
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

type ModuleName = tuple[str, ...]
type Function = ast.FunctionDef | ast.AsyncFunctionDef
type Declaration = Function | ast.ClassDef
type Import = ast.Import | ast.ImportFrom

DECLARATIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
SCOPED_EXPRESSIONS = (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
REFLECTIVE_NAMES = {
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
REFLECTIVE_ATTRIBUTES = REFLECTIVE_NAMES | {"__dict__", "__path__"}


@dataclass(frozen=True, slots=True)
class Definition:
    path: Path
    line: int
    name: str


@dataclass(frozen=True, slots=True)
class ImportBinding:
    module: ModuleName
    exported: tuple[str, ...]
    required_prefix: tuple[str, ...] = ()


@dataclass(slots=True)
class Module:
    path: Path
    content_hash: str
    tree: ast.Module
    table: symtable.SymbolTable
    bindings: dict[str, list[ast.AST]]
    blocked: bool


@dataclass(frozen=True, slots=True)
class Call:
    path: Path
    line: int
    column: int
    expression: tuple[str, ...]
    target: Definition


def _scope_nodes(roots: Sequence[ast.AST], *, binding_headers: bool = False) -> Iterator[ast.AST]:
    stack = list(reversed(roots))
    while stack:
        node = stack.pop()
        yield node
        children = list(ast.iter_child_nodes(node))
        if isinstance(node, DECLARATIONS):
            children = (
                [child for child in children if child not in node.body] if binding_headers else []
            )
        elif isinstance(node, SCOPED_EXPRESSIONS) and not binding_headers:
            children = []
        elif isinstance(node, ast.Lambda):
            children = [node.args]
        stack.extend(reversed(children))


def _alias_name(node: Import, alias: ast.alias) -> str:
    return alias.asname or (
        alias.name.split(".", 1)[0] if isinstance(node, ast.Import) else alias.name
    )


def _dotted(node: ast.expr) -> tuple[str, ...]:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return (node.id, *reversed(parts)) if isinstance(node, ast.Name) else ()


def _read_module(path: Path) -> Module | None:
    try:
        raw = path.read_bytes()
        encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
        source = raw.decode(encoding)
        tree = ast.parse(source, filename=str(path))
        table = symtable.symtable(source, str(path), "exec")
    except (OSError, SyntaxError, UnicodeError):
        return None

    bindings: dict[str, list[ast.AST]] = defaultdict(list)
    for node in _scope_nodes(tree.body, binding_headers=True):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bindings[_alias_name(node, alias)].append(node)
        elif isinstance(node, DECLARATIONS):
            bindings[node.name].append(node)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bindings[node.id].append(node)
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            bindings[node.name].append(node)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bindings[node.rest].append(node)

    blocked = "*" in bindings
    for node in ast.walk(tree):
        if isinstance(node, ast.Global):
            for name in node.names:
                bindings[name].append(node)
        elif isinstance(node, ast.Name) and node.id in REFLECTIVE_NAMES:
            blocked = True
        elif isinstance(node, ast.Attribute):
            if node.attr in REFLECTIVE_ATTRIBUTES or _dotted(node) == ("sys", "modules"):
                blocked = True
            if isinstance(node.ctx, (ast.Store, ast.Del)) and (chain := _dotted(node)):
                bindings[chain[0]].append(node)
    return Module(path, hashlib.sha256(raw).hexdigest(), tree, table, bindings, blocked)


class LocalImports:
    """Resolve literal imports under one explicit source root."""

    def __init__(self, source_root: Path) -> None:
        paths: dict[ModuleName, list[Path]] = defaultdict(list)
        for path in sorted(source_root.rglob("*.py")):
            relative = path.relative_to(source_root)
            package = relative.parts[:-1]
            name = package if path.stem == "__init__" else (*package, path.stem)
            if (
                name
                and all(part.isidentifier() for part in name)
                and path.resolve() == path
                and all(
                    (source_root.joinpath(*package[:depth]) / "__init__.py").is_file()
                    for depth in range(1, len(package) + 1)
                )
            ):
                paths[name].append(path)
        self.modules: dict[ModuleName, Module] = {}
        for name, candidates in paths.items():
            if len(candidates) == 1 and (module := _read_module(candidates[0])) is not None:
                self.modules[name] = module
        self.modules = {
            name: module
            for name, module in self.modules.items()
            if all(
                (parent := self.modules.get(name[:depth])) is not None
                and parent.path.stem == "__init__"
                and not parent.blocked
                for depth in range(1, len(name))
            )
        }
        self.mutated_modules: set[ModuleName] = set()
        for owner, module in self.modules.items():
            for binding_name, sites in module.bindings.items():
                if not any(isinstance(site, ast.Attribute) for site in sites):
                    continue
                for site in sites:
                    if isinstance(site, ast.Import) and (
                        imported := self._import_binding(owner, site, binding_name)
                    ):
                        self.mutated_modules.add(imported.module)

    def _import_binding(self, owner: ModuleName, node: Import, name: str) -> ImportBinding | None:
        alias = next(alias for alias in node.names if _alias_name(node, alias) == name)
        if isinstance(node, ast.Import):
            module = tuple(alias.name.split("."))
            for depth in range(1, len(module)):
                parent = self.modules.get(module[:depth])
                if parent is None or parent.blocked or module[depth] in parent.bindings:
                    return None
            return ImportBinding(module, (), () if alias.asname else module[1:])

        assert isinstance(node, ast.ImportFrom)
        module = tuple(node.module.split(".")) if node.module else ()
        if node.level:
            package = owner if self.modules[owner].path.stem == "__init__" else owner[:-1]
            if len(package) < node.level:
                return None
            module = (*package[: len(package) - node.level + 1], *module)
        return ImportBinding(module, (alias.name,))

    def _binding(self, owner: ModuleName, name: str) -> ast.AST | None:
        module = self.modules.get(owner)
        if (
            module is None
            or module.blocked
            or owner in self.mutated_modules
            or (module.path.stem == "__init__" and (*owner, name) in self.modules)
        ):
            return None
        sites = module.bindings.get(name, [])
        if len(sites) == 1 and sites[0] in module.tree.body:
            return sites[0]
        return None

    def _follow(
        self,
        owner: ModuleName,
        binding: ImportBinding,
        suffix: tuple[str, ...],
        seen: frozenset[tuple[ModuleName, str]],
    ) -> Definition | None:
        prefix = binding.required_prefix
        if suffix[: len(prefix)] != prefix:
            return None
        chain = (*binding.exported, *suffix[len(prefix) :])
        target = binding.module
        if not chain or target == owner or (target, chain[0]) in seen or len(seen) == 16:
            return None
        site = self._binding(target, chain[0])
        if isinstance(site, DECLARATIONS) and len(chain) == 1 and not site.decorator_list:
            return Definition(self.modules[target].path, site.lineno, site.name)
        if isinstance(site, (ast.Import, ast.ImportFrom)):
            imported = self._import_binding(target, site, chain[0])
            if imported is not None:
                return self._follow(target, imported, chain[1:], seen | {(target, chain[0])})
        return None

    def calls(self) -> Iterator[Call]:
        for name, module in self.modules.items():
            if module.blocked:
                continue
            scopes: list[tuple[list[ast.stmt], symtable.SymbolTable | None]] = [
                (module.tree.body, None)
            ]
            for node in module.tree.body:
                if isinstance(node, FUNCTIONS) and not node.type_params:
                    scopes.append((node.body, _child_scope(module.table, node)))
                if isinstance(node, ast.ClassDef) and not node.type_params:
                    class_table = _child_scope(module.table, node)
                    for member in node.body:
                        if isinstance(member, FUNCTIONS) and not member.type_params:
                            scopes.append((member.body, _child_scope(class_table, member)))
            for statements, scope in scopes:
                for call in _scope_nodes(statements):
                    if not isinstance(call, ast.Call) or not (expression := _dotted(call.func)):
                        continue
                    root, *rest = expression
                    if scope is not None and (
                        root not in scope.get_identifiers() or not scope.lookup(root).is_global()
                    ):
                        continue
                    site = self._binding(name, root)
                    if not isinstance(site, (ast.Import, ast.ImportFrom)):
                        continue
                    if scope is None and (site.lineno, site.col_offset) >= (
                        call.func.lineno,
                        call.func.col_offset,
                    ):
                        continue
                    binding = self._import_binding(name, site, root)
                    if binding is not None and (
                        target := self._follow(name, binding, tuple(rest), frozenset())
                    ):
                        yield Call(
                            module.path,
                            call.func.lineno,
                            call.func.col_offset + 1,
                            expression,
                            target,
                        )


def _child_scope(parent: symtable.SymbolTable, node: Declaration) -> symtable.SymbolTable:
    return next(
        child
        for child in parent.get_children()
        if child.get_name() == node.name and child.get_lineno() == node.lineno
    )


def _compare(index: Path, workspace: Path, source_root: Path) -> dict[str, object]:
    imports = LocalImports(source_root)
    calls = {
        (
            call.path.relative_to(workspace).as_posix(),
            call.line,
            call.column,
            ".".join(call.expression),
        ): call
        for call in imports.calls()
    }
    counts: Counter[str] = Counter()
    candidates: list[dict[str, object]] = []
    with closing(sqlite3.connect(f"{index.as_uri()}?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        file_hashes = dict(
            db.execute("SELECT path, content_hash FROM files WHERE language = 'python'")
        )
        stale = [
            module.path.relative_to(workspace).as_posix()
            for module in imports.modules.values()
            if file_hashes.get(module.path.relative_to(workspace).as_posix()) != module.content_hash
        ]
        if stale:
            raise ValueError(f"Missing or stale indexed files: {', '.join(stale)}")
        symbols = {
            (row[0], row[1], row[2]): row[3]
            for row in db.execute(
                "SELECT file_path, start_line, name, id FROM symbols "
                "WHERE language = 'python' AND container_id IS NULL "
                "AND kind IN ('function', 'class')"
            )
        }
        prefix = source_root.relative_to(workspace).as_posix().removesuffix("/")
        for row in db.execute(
            "SELECT from_file_path, start_line, start_byte_col, "
            "coalesce(to_qualified_name, to_name), resolution, to_symbol_id "
            "FROM relations JOIN files ON files.id = relations.file_id "
            "WHERE usage_kind = 'invocation' AND files.language = 'python' "
            "ORDER BY from_file_path, start_line, start_byte_col, to_name"
        ):
            path, line, column, expression, baseline, old_id = row
            if prefix != "." and not path.startswith(prefix + "/"):
                continue
            counts[f"baseline_{baseline}"] += 1
            call = calls.get((path, line, column, expression))
            if call is None:
                continue
            destination = call.target.path.relative_to(workspace).as_posix()
            new_id = symbols.get((destination, call.target.line, call.target.name))
            if new_id is None:
                counts["target_missing_from_index"] += 1
                continue
            comparison = "same" if old_id == new_id else "different" if old_id else "new"
            counts[f"matched_{baseline}_{comparison}"] += 1
            target = asdict(call.target)
            target["path"] = destination
            candidates.append(
                {
                    "path": path,
                    "line": line,
                    "column": column,
                    "expression": expression,
                    "baseline": baseline,
                    "comparison": comparison,
                    "target": target,
                }
            )
    return {
        "parsed_modules": len(imports.modules),
        "blocked_modules": sum(module.blocked for module in imports.modules.values()),
        "ast_candidates": len(calls),
        "counts": dict(counts),
        "candidates": candidates,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--source-root", type=Path, default=Path("src"))
    parser.add_argument("--index", type=Path, required=True)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    source_root = (workspace / args.source_root).resolve()
    if not source_root.is_relative_to(workspace) or not source_root.is_dir():
        parser.error("--source-root must be a directory inside --workspace")
    print(json.dumps(_compare(args.index.resolve(), workspace, source_root), indent=2))


if __name__ == "__main__":
    main()
