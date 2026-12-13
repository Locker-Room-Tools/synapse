"""Offline leads for calls through factories in co-edited Python modules."""

import ast
import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from synapse.core.index import is_test_path
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET, estimate_tokens

MAX_SITES = 64
MAX_RETURNS = 4
type Rows = dict[tuple[str, int], int]
type Function = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True, slots=True)
class Factory:
    path: str
    returns: list[tuple[str, int]]
    methods: dict[tuple[str, str], list[tuple[int, int | None]]]


def _scope(node: ast.AST) -> Iterator[ast.AST]:
    stack = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        yield current
        stack.extend(reversed(list(ast.iter_child_nodes(current))))


def _factories(path: str, tree: ast.Module, rows: Rows, limits: set[str]) -> dict[str, Factory]:
    names = Counter(n.name for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)))
    helpers = {
        n.name: rows[n.name, n.lineno]
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and names[n.name] == 1 and (n.name, n.lineno) in rows
    }
    methods: dict[tuple[str, str], list[tuple[int, int | None]]] = {}
    classes = set()
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef) or names[cls.name] != 1:
            continue
        classes.add(cls.name)
        for method in cls.body:
            if not isinstance(method, ast.FunctionDef) or method.decorator_list:
                continue
            targets: dict[int, int | None] = {}
            row = rows.get((f"{cls.name}.{method.name}", method.lineno))
            if row is not None:
                targets[row] = None
            for stmt in method.body:
                for node in _scope(stmt):
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id in helpers
                    ):
                        targets.setdefault(helpers[node.func.id], node.lineno)
            if targets:
                methods[cls.name, method.name] = list(targets.items())

    result = {}
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or names[fn.name] != 1 or fn.decorator_list:
            continue
        returns = []
        for stmt in fn.body:
            for node in _scope(stmt):
                if isinstance(node, ast.Return):
                    match node.value:
                        case ast.Call(func=ast.Name(id=name)) if name in classes:
                            returns.append((name, node.lineno))
                        case _:
                            returns.append(("", node.lineno))
        if not returns or any(not name for name, _ in returns):
            continue
        if len(returns) > MAX_RETURNS:
            limits.add("returns")
            continue
        result[fn.name] = Factory(path, returns, methods)
    return result


def _sites(test: Function, aliases: dict[str, dict[str, Factory]]) -> Iterator[dict[str, Any]]:
    # Straight-line assignments only. A second assignment can change the receiver.
    shadowed = {
        node.arg if isinstance(node, ast.arg) else node.id
        for node in ast.walk(test)
        if isinstance(node, ast.arg)
        or isinstance(node, ast.Name)
        and isinstance(node.ctx, (ast.Store, ast.Del))
    }
    bound: dict[str, tuple[Factory, str, int]] = {}
    for stmt in test.body:
        for node in _scope(stmt):
            if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                bound.pop(node.id, None)
        match stmt:
            case ast.Assign(
                targets=[ast.Name(id=var)],
                value=ast.Call(func=ast.Attribute(value=ast.Name(id=alias), attr=name)),
            ) if alias not in shadowed:
                if factory := aliases.get(alias, {}).get(name):
                    bound[var] = factory, name, stmt.lineno
            case ast.Assert() | ast.Expr() | ast.Return():
                for node in _scope(stmt):
                    match node:
                        case ast.Call(func=ast.Attribute(value=ast.Name(id=var), attr=method)):
                            if var not in bound:
                                continue
                            factory, name, assigned = bound[var]
                            targets = [
                                (cls, row, via)
                                for cls in dict.fromkeys(cls for cls, _ in factory.returns)
                                for row, via in factory.methods.get((cls, method), ())
                            ]
                            if targets:
                                yield dict(
                                    test=test.name,
                                    line=node.lineno,
                                    assigned=assigned,
                                    module=factory.path,
                                    factory=name,
                                    returns=factory.returns,
                                    method=method,
                                    targets=targets,
                                )


def candidates(page: dict[str, Any], sources: dict[str, bytes], snapshot: str) -> str:
    rows: dict[str, Rows] = {}
    for i, (file, kind, name, _, _, line, handle) in enumerate(page["symbols"]):
        path = page["files"][file][0]
        if isinstance(path, list):
            path = path[1]
        if path in sources and handle and kind in ("function", "method") and not is_test_path(path):
            rows.setdefault(path, {})[name, line] = i
    limits: set[str] = set()
    modules: dict[str, dict[str, Factory]] = {}
    for path, visible in rows.items():
        name = path.removeprefix("src/").removesuffix(".py").replace("/", ".")
        if name in modules:
            modules[name] = {}
            limits.add("module_collision")
        else:
            modules[name] = _factories(path, ast.parse(sources[path]), visible, limits)

    hits: list[dict[str, Any]] = []
    seen = set()
    for path, data in sources.items():
        if not is_test_path(path) or not any(modules.values()):
            continue
        tree = ast.parse(data)
        aliases = {
            item.asname or item.name: modules[f"{stmt.module}.{item.name}"]
            for stmt in tree.body
            if isinstance(stmt, ast.ImportFrom) and not stmt.level
            for item in stmt.names
            if f"{stmt.module}.{item.name}" in modules
        }
        if not aliases:
            continue
        for test in tree.body:
            if isinstance(test, (ast.FunctionDef, ast.AsyncFunctionDef)) and test.name.startswith(
                "test"
            ):
                for site in _sites(test, aliases):
                    key = (path, test.lineno, site["module"], site["factory"], site["method"])
                    if key not in seen:
                        seen.add(key)
                        hits.append(dict(file=path, **site))
                    if len(hits) >= MAX_SITES:
                        limits.add("sites")
                        break
            if "sites" in limits:
                break
        if "sites" in limits:
            break

    def render() -> str:
        return json.dumps(
            dict(
                snapshot=snapshot,
                unverified=hits,
                coverage=dict(
                    exhaustive=False,
                    limits=sorted(limits),
                    scope="first factory method use per top-level test in changed Python files",
                    files=len(sources),
                    max_returns=MAX_RETURNS,
                    max_sites=MAX_SITES,
                    targets=["possible class", "compact row", "optional local call line"],
                    returns=["possible class", "return line"],
                    caveat="syntax only, no branch evaluation or runtime binding",
                ),
            ),
            separators=(",", ":"),
        )

    while estimate_tokens(raw := render()) > INSPECT_DEFAULT_TOKEN_BUDGET:
        limits.add("budget")
        hits.pop()
    return raw
