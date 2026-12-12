"""Conservative lexical binding evidence for direct TypeScript calls."""

import posixpath
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from tree_sitter import Language, Node, Query, QueryCursor, Tree

from synapse.core.languages import load_query
from synapse.core.models import Symbol, SymbolKind


@dataclass(frozen=True, slots=True)
class ModuleBindings:
    exports: Mapping[str, str]
    imports: Mapping[str, str]
    # Call byte -> local implementation ID, or None for a pending named import.
    calls: Mapping[int, str | None]


@lru_cache
def _module_query(language: Language) -> Query:
    return Query(language, load_query("typescript", "module"))


def _names(target: Node, source: bytes) -> set[bytes]:
    """Include nested targets of patterns, parenthesized writes and assertions."""
    names: set[bytes] = set()
    stack = [target]
    while stack:
        node = stack.pop()
        if node.type in {"identifier", "type_identifier", "shorthand_property_identifier_pattern"}:
            names.add(source[node.start_byte : node.end_byte])
        else:
            stack.extend(node.named_children)
    return names


def _has_token(node: Node, token: str) -> bool:
    return any(child.type == token for child in node.children)


def _call_targets(
    captures: dict[str, list[Node]],
    source: bytes,
    functions: Mapping[str, str],
    imports: Mapping[str, str],
    nested: Mapping[str, Mapping[int, tuple[int, str | None]]],
) -> dict[int, str | None]:
    shadows: dict[bytes, list[tuple[int, int, int]]] = defaultdict(list)
    for param in captures.get("parameter", ()):
        owner = param.parent
        if owner is not None and owner.type != "arrow_function":
            parameters = owner.parent
            owner = parameters.parent if parameters is not None else None
        if owner is None:
            return {}
        body = owner.child_by_field_name("body")
        scope_start = body.start_byte if body is not None else owner.end_byte
        for name in _names(param, source):
            if b"\\u" in name:
                return {}
            shadows[name].append((owner.start_byte, owner.end_byte, scope_start))
    targets: dict[int, str | None] = {}
    for call in captures.get("call", ()):
        offset = call.start_byte
        raw = source[offset : call.end_byte]
        key = raw.decode("utf-8", "replace")
        target = functions.get(key)
        closest = -1
        for start, (end, symbol_id) in nested.get(key, {}).items():
            if closest < start <= offset < end:
                closest = start
                target = symbol_id
        # A declaration in a deeper block shadows the parameter in that block
        # only. A same-body collision remains ambiguous.
        if any(
            start <= offset < end and closest <= scope_start
            for start, end, scope_start in shadows.get(raw, ())
        ):
            continue
        if target is not None or (closest == -1 and key in imports):
            targets[offset] = target
    return targets


def module_bindings(
    language: str,
    grammar: Language,
    tree: Tree,
    source: bytes,
    symbols: Sequence[Symbol],
) -> ModuleBindings | None:
    if language != "typescript" or tree.root_node.has_error:
        return None
    captures = QueryCursor(_module_query(grammar)).captures(tree.root_node)
    if "unsafe" in captures or any(
        source[n.start_byte : n.end_byte] == b"eval" for n in captures.get("call", ())
    ):
        return None
    functions: dict[str, str] = {}
    exports: dict[str, str] = {}
    imports: dict[str, str] = {}
    by_start = {s.start_byte: s for s in symbols if s.kind == SymbolKind.FUNCTION}
    nested: dict[str, dict[int, tuple[int, str | None]]] = defaultdict(dict)
    accepted: set[int] = set()
    for kind in ("local", "exported"):
        for node in captures.get(kind, ()):
            symbol = by_start.get(node.start_byte)
            name = node.child_by_field_name("name")
            if symbol is None or name is None or symbol.name in functions:
                continue
            functions[symbol.name] = symbol.id
            accepted.add(name.start_byte)
            if (
                kind == "exported"
                and node.parent is not None
                and not _has_token(node.parent, "default")
            ):
                exports[symbol.name] = symbol.id
    for binding in captures.get("block_binding", ()):
        declarator = binding.parent
        declaration = declarator.parent if declarator is not None else None
        block = declaration.parent if declaration is not None else None
        if block is None or block.type != "statement_block":
            continue
        for raw in _names(binding, source):
            nested[raw.decode("utf-8", "replace")][block.start_byte] = (block.end_byte, None)
        accepted.add(binding.start_byte)
    for node in captures.get("nested", ()):
        body = node.parent
        name = node.child_by_field_name("name")
        symbol = by_start.get(node.start_byte)
        if body is None or symbol is None or name is None:
            continue
        if body.parent is not None and body.parent.type in {"internal_module", "module"}:
            continue
        blocks = nested[symbol.name]
        # An ambiguous inner declaration also blocks any outer binding.
        target = symbol.id if body.start_byte not in blocks else None
        blocks[body.start_byte] = (body.end_byte, target)
        accepted.add(name.start_byte)
    for name in captures.get("imported", ()):
        specifier = name.parent
        statement = specifier
        while statement is not None and statement.type != "import_statement":
            statement = statement.parent
        if (
            specifier is None
            or statement is None
            or _has_token(specifier, "type")
            or _has_token(statement, "type")
        ):
            continue
        path = statement.child_by_field_name("source")
        if path is None:
            continue
        spec = source[path.start_byte + 1 : path.end_byte - 1].decode("utf-8", "replace")
        key = source[name.start_byte : name.end_byte].decode("utf-8", "replace")
        if (
            spec.startswith(("./", "../"))
            and spec.endswith(".js")
            and key not in functions
            and key not in imports
        ):
            imports[key] = spec
            accepted.add(name.start_byte)
    for binding in captures.get("binding", ()):
        if rb"\u" in source[binding.start_byte : binding.end_byte]:
            return None
        if binding.start_byte in accepted:
            continue
        for raw in _names(binding, source):
            key = raw.decode("utf-8", "replace")
            nested.pop(key, None)
            functions.pop(key, None)
            exports.pop(key, None)
            imports.pop(key, None)
    return ModuleBindings(
        exports, imports, _call_targets(captures, source, functions, imports, nested)
    )


_COMPETITORS = (".tsx", ".d.ts", ".js", ".jsx")


def competing_module_exists(root: Path, target: str) -> bool:
    """Veto a pending or ignored sibling without using it as binding evidence."""
    stem = target.removesuffix(".ts")
    for suffix in _COMPETITORS:
        try:
            (root / (stem + suffix)).lstat()
        except FileNotFoundError:
            continue
        except OSError:
            return True
        return True
    return False


def import_target(path: str, spec: str, files: Collection[str]) -> str | None:
    if any(char in spec for char in "\\%?#:") or "/../" in spec.lstrip("./"):
        return None
    stem = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec[:-3]))
    target = stem + ".ts"
    if (
        stem.startswith("../")
        or target.endswith(".d.ts")
        or target not in files
        or any(stem + suffix in files for suffix in _COMPETITORS)
    ):
        return None
    return target
