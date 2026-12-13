"""Offline leads for calls through factories in co-edited Python modules."""

import ast
import inspect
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
    signature: inspect.Signature
    guard: ast.expr | None
    returns: list[tuple[str, int]]
    methods: dict[tuple[str, str], list[tuple[int, int | None]]]

    def select(self, call: ast.Call) -> list[tuple[str, int]]:
        if any(isinstance(arg, ast.Starred) for arg in call.args):
            return []
        keywords = {kw.arg: kw.value for kw in call.keywords if kw.arg is not None}
        if len(keywords) != len(call.keywords):
            return []
        try:
            bound = self.signature.bind(*call.args, **keywords)
        except TypeError:
            return []
        bound.apply_defaults()
        guard = self.guard
        negate = isinstance(guard, ast.UnaryOp) and isinstance(guard.op, ast.Not)
        if isinstance(guard, ast.UnaryOp) and negate:
            guard = guard.operand
        if isinstance(guard, ast.Name):
            arg = bound.arguments.get(guard.id)
            if isinstance(arg, ast.Constant) and isinstance(arg.value, bool):
                return [self.returns[0 if arg.value != negate else 1]]
        return self.returns


def _signature(args: ast.arguments) -> inspect.Signature:
    param = inspect.Parameter
    positional = [*args.posonlyargs, *args.args]
    defaults = [param.empty] * (len(positional) - len(args.defaults)) + args.defaults
    result = [
        param(
            arg.arg,
            param.POSITIONAL_ONLY if arg in args.posonlyargs else param.POSITIONAL_OR_KEYWORD,
            default=default,
        )
        for arg, default in zip(positional, defaults, strict=True)
    ]
    if args.vararg:
        result.append(param(args.vararg.arg, param.VAR_POSITIONAL))
    result.extend(
        param(arg.arg, param.KEYWORD_ONLY, default=default or param.empty)
        for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True)
    )
    if args.kwarg:
        result.append(param(args.kwarg.arg, param.VAR_KEYWORD))
    return inspect.Signature(result)


def _bindings(stmt: ast.AST) -> Iterator[str]:
    """Over-approximate lexical writes, including attribute overrides."""
    stack = [stmt]
    while stack:
        node = stack.pop()
        match node:
            case ast.ClassDef() | ast.FunctionDef() | ast.AsyncFunctionDef():
                yield node.name
                continue
            case ast.Name(ctx=ast.Store() | ast.Del()):
                yield node.id
            case ast.Attribute(value=ast.Name(id=name), ctx=ast.Store() | ast.Del()):
                yield name
            case ast.alias():
                yield node.asname or node.name.split(".")[0]
            case ast.arg():
                yield node.arg
            case ast.MatchAs() | ast.MatchStar() | ast.ExceptHandler():
                if node.name:
                    yield node.name
            case ast.MatchMapping(rest=str(name)):
                yield name
            case ast.Nonlocal() | ast.Global():
                yield from node.names
        stack.extend(ast.iter_child_nodes(node))


def _locals(fn: Function) -> set[str]:
    return {name for node in [fn.args, *fn.body] for name in _bindings(node)}


def _scope(node: ast.AST) -> Iterator[ast.AST]:
    stack = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        yield current
        stack.extend(reversed(list(ast.iter_child_nodes(current))))


def _factories(path: str, tree: ast.Module, rows: Rows, limits: set[str]) -> dict[str, Factory]:
    names = Counter(_bindings(tree))
    if "*" in names:
        return {}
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
        members = Counter(name for stmt in cls.body for name in _bindings(stmt))
        for method in cls.body:
            if not isinstance(method, ast.FunctionDef) or method.decorator_list:
                continue
            if members[method.name] != 1:
                continue
            shadowed = _locals(method)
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
                        and node.func.id not in shadowed
                    ):
                        targets.setdefault(helpers[node.func.id], node.lineno)
            if targets:
                methods[cls.name, method.name] = list(targets.items())

    result = {}
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or names[fn.name] != 1 or fn.decorator_list:
            continue
        shadowed = _locals(fn)
        returns = []
        for stmt in fn.body:
            for node in _scope(stmt):
                if isinstance(node, ast.Return):
                    match node.value:
                        case ast.Call(func=ast.Name(id=name)) if (
                            name in classes and name not in shadowed
                        ):
                            returns.append((name, node.lineno))
                        case _:
                            returns.append(("", node.lineno))
        if not returns or any(not name for name, _ in returns):
            continue
        if len(returns) > MAX_RETURNS:
            limits.add("returns")
            continue
        body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
        match body:
            case [ast.Return()]:
                guard = None
            case [ast.If(test=guard, body=[ast.Return()], orelse=[]), ast.Return()] | [
                ast.If(test=guard, body=[ast.Return()], orelse=[ast.Return()])
            ]:
                pass
            case _:
                continue
        result[fn.name] = Factory(path, _signature(fn.args), guard, returns, methods)
    return result


def _sites(test: Function, aliases: dict[str, dict[str, Factory]]) -> Iterator[dict[str, Any]]:
    # Straight-line assignments only. A second assignment can change the receiver.
    shadowed = _locals(test)
    bound: dict[str, tuple[Factory, str, int, list[tuple[str, int]]]] = {}
    for stmt in test.body:
        for name in _bindings(stmt):
            bound.pop(name, None)
        match stmt:
            case ast.Assign(
                targets=[ast.Name(id=var)],
                value=ast.Call(func=ast.Attribute(value=ast.Name(id=alias), attr=name)) as call,
            ) if alias not in shadowed:
                if factory := aliases.get(alias, {}).get(name):
                    bound[var] = factory, name, stmt.lineno, factory.select(call)
            case ast.Assert() | ast.Expr() | ast.Return():
                for node in _scope(stmt):
                    match node:
                        case ast.Call(func=ast.Attribute(value=ast.Name(id=var), attr=method)):
                            if var not in bound:
                                continue
                            factory, name, assigned, returns = bound[var]
                            targets = [
                                (cls, row, via)
                                for cls in dict.fromkeys(cls for cls, _ in returns)
                                for row, via in factory.methods.get((cls, method), ())
                            ]
                            if targets:
                                yield dict(
                                    test=test.name,
                                    line=node.lineno,
                                    assigned=assigned,
                                    module=factory.path,
                                    factory=name,
                                    returns=returns,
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
    names = {
        path: path.removeprefix("src/")
        .removesuffix(".py")
        .removesuffix("/__init__")
        .replace("/", ".")
        for path in sources
    }
    counts = Counter(names.values())
    for path, visible in rows.items():
        name = names[path]
        if counts[name] > 1:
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
        bindings = Counter(_bindings(tree))
        if "*" in bindings:
            continue
        aliases = {
            item.asname or item.name: modules[f"{stmt.module}.{item.name}"]
            for stmt in tree.body
            if isinstance(stmt, ast.ImportFrom) and not stmt.level
            for item in stmt.names
            if bindings[item.asname or item.name] == 1 and f"{stmt.module}.{item.name}" in modules
        }
        if not aliases:
            continue
        for test in tree.body:
            if (
                isinstance(test, (ast.FunctionDef, ast.AsyncFunctionDef))
                and bindings[test.name] == 1
                and test.name.startswith("test")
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
                    caveat="literal bool guards only, no runtime binding",
                ),
            ),
            separators=(",", ":"),
        )

    while estimate_tokens(raw := render()) > INSPECT_DEFAULT_TOKEN_BUDGET:
        limits.add("budget")
        hits.pop()
    return raw
