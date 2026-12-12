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


def _top_level_class(node: Node) -> bool:
    if node.type not in {"class_declaration", "abstract_class_declaration"}:
        return False
    parent = node.parent
    if parent is not None and parent.type == "export_statement":
        if _has_token(parent, "decorator"):
            return False
        parent = parent.parent
    return parent is not None and parent.type == "program" and not _has_token(node, "decorator")


def _base_methods(base: Node, methods: Mapping[int, str]) -> dict[tuple[bool, bytes], str]:
    """Separate prototype and static members. Only a single method body qualifies."""
    body = base.child_by_field_name("body")
    if body is None:
        return {}
    targets: dict[tuple[bool, bytes], str] = {}
    seen: set[tuple[bool, bytes]] = set()
    for member in body.named_children:
        if member.type in {"decorator", "class_static_block"} or _has_token(member, "decorator"):
            return {}
        key = member.child_by_field_name("name")
        if key is None:
            continue
        name = key.text or b""
        if key.type in {"computed_property_name", "string"} or rb"\u" in name:
            return {}
        if member.type == "method_signature" or name == b"constructor":
            continue
        slot = (_has_token(member, "static"), name)
        if slot in seen:
            targets.pop(slot, None)
            continue
        seen.add(slot)
        if (
            member.start_byte in methods
            and not _has_token(member, "get")
            and not _has_token(member, "set")
            and not any(
                c.type == "accessibility_modifier" and c.text == b"private" for c in member.children
            )
        ):
            targets[slot] = methods[member.start_byte]
    return targets


def _super_owner(call: Node) -> tuple[Node, bool] | None:
    # Arrows inherit super. A nested object method or class starts a new scope.
    method = call.parent
    while method is not None and method.type != "method_definition":
        if method.type in {
            "class_body",
            "function_expression",
            "function_declaration",
            "generator_function",
            "generator_function_declaration",
        }:
            return None
        method = method.parent
    if method is None:
        return None
    body = method.child_by_field_name("body")
    if body is None or body.start_byte > call.start_byte:
        return None
    parent = method.parent
    if (
        parent is None
        or parent.type != "class_body"
        or parent.parent is None
        or not _top_level_class(parent.parent)
    ):
        return None
    return parent.parent, _has_token(method, "static")


def _super_targets(
    captures: dict[str, list[Node]], source: bytes, symbols: Sequence[Symbol]
) -> dict[int, str]:
    classes: dict[bytes, Node] = {}
    blocked: set[bytes] = set()
    for binding in captures.get("binding", ()):
        owner = binding.parent
        name = source[binding.start_byte : binding.end_byte]
        if owner is not None and _top_level_class(owner) and name not in classes:
            classes[name] = owner
        else:
            blocked.update(_names(binding, source))
    for deleted in captures.get("deleted", ()):
        blocked.update(_names(deleted, source))

    methods = {s.start_byte: s.id for s in symbols if s.kind == SymbolKind.METHOD}
    members: dict[bytes, dict[tuple[bool, bytes], str]] = {}
    targets: dict[int, str] = {}
    for call in captures["super_call"]:
        caller = _super_owner(call)
        if caller is None:
            continue
        derived, static = caller
        bases = [
            value
            for heritage in derived.named_children
            if heritage.type == "class_heritage"
            for clause in heritage.named_children
            if clause.type == "extends_clause"
            for value in clause.children_by_field_name("value")
        ]
        if len(bases) != 1 or bases[0].type != "identifier":
            continue
        key = source[bases[0].start_byte : bases[0].end_byte]
        base = classes.get(key)
        if base is None or key in blocked or base.end_byte > derived.start_byte:
            continue
        if key not in members:
            members[key] = _base_methods(base, methods)
        slot = (static, source[call.start_byte : call.end_byte])
        if target := members[key].get(slot):
            targets[call.start_byte] = target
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
    calls = _call_targets(captures, source, functions, imports, nested)
    if "super_call" in captures:
        calls.update(_super_targets(captures, source, symbols))
    return ModuleBindings(exports, imports, calls)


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
