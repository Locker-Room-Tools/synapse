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
class ImportedCall:
    spec: str
    # A missing base identifies a bare function call.
    base: str | None = None
    static: bool = False
    inherited: bool = False


type _MethodSlot = tuple[bool, str]
type _Slots = dict[_MethodSlot, str | None]


@dataclass(frozen=True, slots=True)
class ClassMethods:
    # A present slot with no implementation still blocks inheritance.
    own: _Slots
    parent: _Slots | tuple[str, str] | None

    def lookup(self, slot: _MethodSlot, *, inherited: bool = False) -> str | ImportedCall | None:
        if slot in self.own or inherited or self.parent is None:
            return self.own.get(slot)
        if isinstance(self.parent, dict):
            return self.parent.get(slot)
        spec, name = self.parent
        return ImportedCall(spec, name, slot[0], inherited=True)


@dataclass(frozen=True, slots=True)
class ModuleBindings:
    exports: Mapping[str, str]
    imports: Mapping[str, str]
    calls: Mapping[int, str | ImportedCall]
    methods: Mapping[str, ClassMethods]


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
) -> dict[int, str | ImportedCall]:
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
    targets: dict[int, str | ImportedCall] = {}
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
        if target is not None:
            targets[offset] = target
        elif closest == -1 and key in imports:
            targets[offset] = ImportedCall(imports[key])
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


def _base_methods(base: Node, methods: Mapping[int, str]) -> _Slots | None:
    """Separate prototype and static members. Only a single method body qualifies."""
    body = base.child_by_field_name("body")
    if body is None:
        return None
    targets: _Slots = {}
    seen: set[_MethodSlot] = set()
    for member in body.named_children:
        if member.type in {"decorator", "class_static_block"} or _has_token(member, "decorator"):
            return None
        key = member.child_by_field_name("name")
        if key is None:
            continue
        name = key.text or b""
        if key.type in {"computed_property_name", "string"} or rb"\u" in name:
            return None
        private = any(
            c.type == "accessibility_modifier" and c.text == b"private" for c in member.children
        )
        if name == b"constructor":
            parameters = member.child_by_field_name("parameters")
            if parameters is not None:
                for parameter in parameters.named_children:
                    if _has_token(parameter, "accessibility_modifier") or _has_token(
                        parameter, "readonly"
                    ):
                        pattern = parameter.child_by_field_name("pattern")
                        if (
                            pattern is None
                            or pattern.type != "identifier"
                            or rb"\u" in (pattern.text or b"")
                        ):
                            return None
                        field = (False, (pattern.text or b"").decode("utf-8", "replace"))
                        targets[field] = None
                        seen.add(field)
            continue
        slot = (_has_token(member, "static"), name.decode("utf-8", "replace"))
        targets.setdefault(slot, None)
        if member.type == "method_signature" and not private:
            continue
        if slot in seen:
            targets[slot] = None
            continue
        seen.add(slot)
        if (
            member.start_byte in methods
            and not _has_token(member, "get")
            and not _has_token(member, "set")
            and not private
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


def _class_bindings(
    captures: dict[str, list[Node]],
    source: bytes,
    symbols: Sequence[Symbol],
    imports: Mapping[str, str],
    calls: dict[int, str | ImportedCall],
) -> dict[str, ClassMethods]:
    classes: dict[bytes, Node] = {}
    blocked: set[bytes] = set()
    for binding in captures.get("binding", ()):
        owner = binding.parent
        name = source[binding.start_byte : binding.end_byte]
        if (
            owner is not None
            and owner.type == "import_specifier"
            and name.decode("utf-8", "replace") in imports
        ):
            continue
        if owner is not None and _top_level_class(owner) and name not in classes:
            classes[name] = owner
        else:
            blocked.update(_names(binding, source))
    for deleted in captures.get("deleted", ()):
        blocked.update(_names(deleted, source))
    for arguments in captures.get("mutation_arguments", ()):
        target_node = next((node for node in arguments.named_children if not node.is_extra), None)
        if target_node is not None:
            blocked.update(_names(target_node, source))

    methods = {s.start_byte: s.id for s in symbols if s.kind == SymbolKind.METHOD}
    members: dict[bytes, _Slots | None] = {}
    exported: dict[str, ClassMethods] = {}

    def base_of(derived: Node) -> bytes | None:
        bases = [
            value
            for heritage in derived.named_children
            if heritage.type == "class_heritage"
            for clause in heritage.named_children
            if clause.type == "extends_clause"
            for value in clause.children_by_field_name("value")
        ]
        if len(bases) != 1 or bases[0].type != "identifier":
            return None
        key = source[bases[0].start_byte : bases[0].end_byte]
        if key in blocked:
            return None
        if key.decode("utf-8", "replace") in imports:
            return key
        base = classes.get(key)
        return key if base is not None and base.end_byte <= derived.start_byte else None

    def slots(key: bytes) -> _Slots | None:
        if key not in members:
            members[key] = _base_methods(classes[key], methods)
        return members[key]

    def class_methods(key: bytes) -> ClassMethods | None:
        own = slots(key)
        if own is None:
            return None
        parent = base_of(classes[key])
        if parent is None:
            return ClassMethods(own, None)
        name = parent.decode("utf-8", "replace")
        return ClassMethods(own, (imports[name], name) if name in imports else slots(parent))

    conflicts = {n.text for n in captures.get("export_name", ())}
    opaque_export = any(
        n.type == "string" or rb"\u" in (n.text or b"") for n in captures.get("export_name", ())
    )
    for key, declaration in classes.items():
        parent = declaration.parent
        if (
            not opaque_export
            and key not in blocked
            and key not in conflicts
            and parent is not None
            and parent.type == "export_statement"
            and not _has_token(parent, "default")
            and (candidate := class_methods(key))
        ):
            exported[key.decode("utf-8", "replace")] = candidate

    for call in captures.get("super_call", ()):
        caller = _super_owner(call)
        if caller is None:
            continue
        derived, static = caller
        base_key = base_of(derived)
        if base_key is None:
            continue
        imported = base_key.decode("utf-8", "replace")
        if imported in imports:
            calls[call.start_byte] = ImportedCall(imports[imported], imported, static)
            continue
        slot = (static, source[call.start_byte : call.end_byte].decode("utf-8", "replace"))
        if (candidate := class_methods(base_key)) and (target := candidate.lookup(slot)):
            calls[call.start_byte] = target
    return exported


def module_query_text(language: str, tree: Tree, path: Path | None = None) -> str:
    """Only clean, non-symlinked TypeScript sources can supply module proofs."""
    if (
        language != "typescript"
        or tree.root_node.has_error
        or (path is not None and path.is_symlink())
    ):
        return ""
    return load_query(language, "module")


def module_bindings(
    language: str,
    grammar: Language,
    tree: Tree,
    source: bytes,
    symbols: Sequence[Symbol],
) -> ModuleBindings | None:
    """Extract bindings independently when no joint query results are available."""
    if not module_query_text(language, tree):
        return None
    captures = QueryCursor(_module_query(grammar)).captures(tree.root_node)
    return _collect_bindings(captures, source, symbols)


def _collect_bindings(
    captures: dict[str, list[Node]], source: bytes, symbols: Sequence[Symbol]
) -> ModuleBindings | None:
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
    methods = (
        _class_bindings(captures, source, symbols, imports, calls)
        if "super_call" in captures or "exported_class" in captures
        else {}
    )
    return ModuleBindings(exports, imports, calls, methods)


_COMPETITORS = (".tsx", ".d.ts", ".js", ".jsx")


def competing_module_exists(root: Path, target: str, *, include_target: bool = False) -> bool:
    """Check for pending or ignored siblings and optionally the target itself."""
    stem = target.removesuffix(".ts")
    for suffix in (".ts", *_COMPETITORS) if include_target else _COMPETITORS:
        try:
            (root / (stem + suffix)).lstat()
        except FileNotFoundError:
            continue
        except OSError:
            return True
        return True
    return False


def import_target(
    path: str, spec: str, files: Collection[str], dependencies: set[str] | None = None
) -> str | None:
    if any(char in spec for char in "\\%?#:") or "/../" in spec.lstrip("./"):
        return None
    stem = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec[:-3]))
    target = stem + ".ts"
    if stem.startswith("../") or target.endswith(".d.ts"):
        return None
    if dependencies is not None:
        dependencies.add(target)
    if target not in files or any(stem + suffix in files for suffix in _COMPETITORS):
        return None
    return target
