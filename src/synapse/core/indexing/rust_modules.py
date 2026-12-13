"""Conservative Rust file modules, explicit exports and inherent calls."""

import re
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from tree_sitter import Node, Tree

from synapse.core.models import Symbol, SymbolKind

MAX_RUST_MODULE_BYTES = 4 * 1024 * 1024
_MAX_EXPORTS = 8


@dataclass(slots=True)
class RustModule:
    children: set[str] = field(default_factory=set)
    functions: dict[str, str] = field(default_factory=dict)
    exports: dict[str, tuple[str, ...]] = field(default_factory=dict)
    associated: dict[tuple[str, str], tuple[str, str | None]] = field(default_factory=dict)
    field_calls: set[int] = field(default_factory=set)
    # Site byte -> (caller byte, inherent method ID or callable path).
    calls: dict[int, tuple[int, str | tuple[str, ...]]] = field(default_factory=dict)


def _text(node: Node | None) -> str:
    return (node.text or b"").decode("utf8", "replace") if node else ""


def _safe(item: Node) -> bool:
    attributes = item.child_by_field_name("attributes")
    return not attributes or all(
        _text(attr)
        in {"#[inline]", "#[inline(always)]", "#[inline(never)]", "#[cold]", "#[track_caller]"}
        or (item.type == "use_declaration" and _text(attr).startswith("#[allow("))
        or (item.type in {"struct_item", "enum_item"} and _text(attr).startswith("#[derive("))
        or re.fullmatch(r"#\[cfg_attr\([^(),\[\]]+,\s*inline\)\]", _text(attr)) is not None
        for attr in attributes.named_children
        if attr.type == "attribute_item"
    )


def _crate_visible(item: Node) -> bool:
    return any(
        n.type == "visibility_modifier" and _text(n) in {"pub", "pub(crate)"}
        for n in item.named_children
    )


def _imports(node: Node, prefix: str = "") -> Iterator[tuple[str, str]]:
    if node.type == "scoped_use_list":
        prefix += _text(node.child_by_field_name("path")) + "::"
        for child in node.named_children:
            if child.type == "use_list":
                yield from _imports(child, prefix)
    elif node.type == "use_list":
        for child in node.named_children:
            if not child.is_extra:
                yield from _imports(child, prefix)
    elif node.type == "use_as_clause":
        yield (
            _text(node.child_by_field_name("alias")),
            prefix + _text(node.child_by_field_name("path")),
        )
    else:
        yield _text(node).split("::")[-1], prefix + _text(node)


_PATH = re.compile(r"[a-zA-Z_]\w*(?:::[a-zA-Z_]\w*)*", re.ASCII)


def _receiver(function: Node) -> str | None:
    params = function.child_by_field_name("parameters")
    first = params.named_child(0) if params and params.named_child_count else None
    if not first or first.type != "self_parameter" or first.child_by_field_name("attributes"):
        return None
    if first.children[0].type != "&":
        return "value"
    return "mutable" if any(n.type == "mutable_specifier" for n in first.children) else "shared"


type _Methods = dict[str, tuple[str, str | None]]


def _methods(
    root: Node,
    symbols: Sequence[Symbol],
    types: dict[str, tuple[str, ...] | None],
    module: RustModule,
) -> dict[int | str, _Methods]:
    ids = {s.start_byte: s.id for s in symbols if s.kind == SymbolKind.METHOD}
    methods: dict[int | str, _Methods] = {}
    declared: set[tuple[str, str]] = set()
    groups: dict[tuple[str, ...], tuple[_Methods, set[str]]] = {}
    for impl in root.named_children:
        if impl.type != "impl_item" or impl.child_by_field_name("trait"):
            continue
        owner = impl.child_by_field_name("type")
        if owner and owner.type == "generic_type":
            owner = owner.child_by_field_name("type")
        body = impl.child_by_field_name("body")
        if not body or not owner or owner.type != "type_identifier":
            continue
        struct = _text(owner)
        if struct not in types:
            continue
        # Share only identical type arguments, generic bounds and where clauses.
        header = tuple(
            _text(node)
            for node in impl.named_children
            if node != body and node.type != "attributes"
        )
        if any("!" in part or "#" in part for part in header):
            continue
        group, seen = groups.setdefault(header, ({}, set()))
        expected = types[struct]
        named = header == expected
        safe = _safe(impl)
        if safe:
            methods[impl.id] = group
            if named and len(header) == 1:
                methods[struct] = group
        for item in body.named_children:
            name = _text(item.child_by_field_name("name")).removeprefix("r#")
            if name in seen:
                group.pop(name, None)
            elif safe and item.start_byte in ids and _safe(item):
                group[name] = (ids[item.start_byte], _receiver(item))
            seen.add(name)
            if expected is None:
                continue
            # A different impl header can compete for the same imported name.
            key = struct, name
            if key in declared:
                module.associated.pop(key, None)
            elif named and name in group and _crate_visible(item):
                # An inaccessible inherent method can lose to a trait method.
                module.associated[key] = group[name]
            declared.add(key)
    return methods


def _expand(path: tuple[str, ...], suffix: Sequence[str]) -> tuple[str, ...] | None:
    if path[-1] == "self":
        # Grouped self imports bind a type namespace name, never a value.
        if not suffix:
            return None
        path = path[:-1]
    return (*path, *suffix)


def _call_path(
    first: str, rest: Sequence[str], imports: dict[str, tuple[str, ...]], module: RustModule
) -> tuple[str, ...] | None:
    if first in module.exports and not rest:
        return ("self", first)
    if first in imports:
        # A bare import can only resolve through a declared child at the crate root.
        head = imports[first][0]
        if head not in {"self", "super", "crate"} and head not in module.children:
            return None
        return _expand(imports[first], rest)
    if first in {"crate", "super", "self"}:
        return (first, *rest)
    if first in module.children and rest:
        return ("self", first, *rest)
    return None


_LIFETIMES = re.compile(r"<'[a-zA-Z_]\w*(?:,\s*'[a-zA-Z_]\w*)*>")


def _concrete(item: Node) -> str:
    typ = item.child_by_field_name("type")
    if typ and typ.type == "generic_type":
        if not _LIFETIMES.fullmatch(_text(typ.child_by_field_name("type_arguments"))):
            return ""
        typ = typ.child_by_field_name("type")
    return _text(typ) if typ and typ.type in {"type_identifier", "scoped_type_identifier"} else ""


def _fields(item: Node) -> dict[str, str]:
    body = item.child_by_field_name("body")
    params = _text(item.child_by_field_name("type_parameters"))
    if not body or (params and not _LIFETIMES.fullmatch(params)):
        return {}
    fields: dict[str, str] = {}
    for child in body.named_children:
        # Field attributes are siblings. Conditional fields can change the type.
        if child.type == "attributes" and any(
            n.type == "attribute_item" for n in child.named_children
        ):
            return {}
        if child.type == "field_declaration":
            name = _text(child.child_by_field_name("name")).removeprefix("r#")
            if name in fields:
                return {}
            fields[name] = _concrete(child)
    return fields


def rust_module(
    language: str,
    tree: Tree,
    symbols: Sequence[Symbol],
    usages: Sequence[tuple[int, dict[str, list[Node]]]],
) -> RustModule | None:
    if (
        language != "rust"
        or tree.root_node.has_error
        or tree.root_node.end_byte > MAX_RUST_MODULE_BYTES
    ):
        return None
    module = RustModule()
    declarations = {s.start_byte: s for s in symbols if s.kind == SymbolKind.FUNCTION}
    names: Counter[str] = Counter()
    imports: dict[str, tuple[str, ...]] = {}
    # Expected inherent headers for unqualified struct owners.
    types: dict[str, tuple[str, ...] | None] = {}
    fields: dict[str, dict[str, str]] = {}
    child_exports: set[str] = set()
    for item in tree.root_node.named_children:
        if item.type == "use_declaration":
            argument = item.child_by_field_name("argument")
            if not argument or _text(argument).count("{") > 32:
                return None
            visible = _crate_visible(item)
            safe = _safe(item)
            for alias, path in _imports(argument):
                if not _PATH.fullmatch(path) or not alias.isidentifier():
                    return None
                parts = tuple(path.split("::"))
                if parts[-1] == "self":
                    if len(parts) < 2:
                        return None
                    if alias == "self":
                        alias = parts[-2]
                names[alias] += 1
                if safe:
                    imports[alias] = parts
                if visible:
                    if safe:
                        module.exports[alias] = parts
                    # A module can expose a same-named value in a separate namespace.
                    if parts[-2:] == (alias, alias) and parts[:-2] in {(), ("crate",), ("self",)}:
                        child_exports.add(alias)
            continue
        name = _text(item.child_by_field_name("name")).removeprefix("r#")
        names[name] += 1
        if item.type == "mod_item":
            if "path" in _text(item.child_by_field_name("attributes")):
                return None
            if _safe(item) and not item.child_by_field_name("body"):
                module.children.add(name)
        elif item.type in {"struct_item", "enum_item"} and _safe(item):
            params = _text(item.child_by_field_name("type_parameters"))
            types[name] = None
            if item.type == "struct_item":
                fields[name] = _fields(item)
                if not params:
                    types[name] = (name,)
                elif re.fullmatch(r"<'[a-zA-Z_]\w*>", params):
                    types[name] = (params, name + params)
        elif item.type == "function_item" and _safe(item) and item.start_byte in declarations:
            module.functions[name] = declarations[item.start_byte].id

    for name, count in names.items():
        if count > 1:
            imports.pop(name, None)
            module.functions.pop(name, None)
            types.pop(name, None)
            fields.pop(name, None)
            if count != 2 or name not in module.children or name not in child_exports:
                module.exports.pop(name, None)
                module.children.discard(name)

    methods = _methods(tree.root_node, symbols, types, module)

    shadows: dict[int, set[str]] = {}
    barriers: set[int] = set()
    for _, match in usages:
        for key in ("barrier", "module.barrier", "shadow", "module.shadow", "shadow.outer"):
            for node in match.get(key, ()):
                parent = node.parent
                if parent and key == "shadow.outer":
                    parent = parent.parent
                while parent and parent.type not in {"function_item", "impl_item", "trait_item"}:
                    parent = parent.parent
                if parent:
                    if key.endswith("barrier"):
                        barriers.add(parent.id)
                    else:
                        shadows.setdefault(parent.id, set()).update(re.findall(r"\w+", _text(node)))

    for _, match in usages:
        for node in match.get("dispatch.local_function", ()) or match.get("dispatch.external", ()):
            parent = node.parent
            if not parent:
                continue
            receiver = parent.type == "field_expression"
            field_name = ""
            if receiver:
                value = parent.child_by_field_name("value")
                if value and value.type == "field_expression":
                    field_name = _text(value.child_by_field_name("field"))
                    value = value.child_by_field_name("value")
                if not value or value.type != "self":
                    continue
                path = _text(node)
            elif parent.type == "scoped_identifier":
                if not parent.parent or parent.parent.type not in {
                    "call_expression",
                    "generic_function",
                }:
                    continue
                path = _text(parent)
            elif "dispatch.local_function" in match:
                path = _text(node)
            else:
                continue
            if not _PATH.fullmatch(path):
                continue
            first, *rest = path.split("::")
            inherent = receiver or (len(rest) == 1 and (first == "Self" or first in methods))
            if inherent:
                parts = ()
            else:
                expanded = _call_path(first, rest, imports, module)
                if not expanded:
                    continue
                parts = expanded
            owner = None
            while parent and parent.type != "source_file":
                if parent.type in {
                    "closure_expression",
                    "async_block",
                    "mod_item",
                    "const_item",
                    "static_item",
                    "const_block",
                }:
                    break
                if not _safe(parent):
                    break
                if parent.type in {"function_item", "trait_item", "impl_item"}:
                    if parent.id in barriers or first in shadows.get(parent.id, ()):
                        break
                    if owner is None and parent.type == "function_item":
                        owner = parent
                parent = parent.parent
            else:
                if owner is None:
                    continue
                if field_name:
                    impl = owner.parent.parent if owner.parent else None
                    if not impl or impl.type != "impl_item" or _receiver(owner) != "value":
                        continue
                    params = _text(impl.child_by_field_name("type_parameters"))
                    if params and not _LIFETIMES.fullmatch(params):
                        continue
                    typ = fields.get(_concrete(impl), {}).get(field_name, "")
                    if not _PATH.fullmatch(typ):
                        continue
                    head, *tail = typ.split("::")
                    target = _call_path(head, [*tail, path], imports, module)
                    if target:
                        module.field_calls.add(node.start_byte)
                        module.calls[node.start_byte] = (owner.start_byte, target)
                elif inherent:
                    if receiver or first == "Self":
                        impl = owner.parent.parent if owner.parent else None
                        if not impl:
                            continue
                        group = methods.get(impl.id)
                    else:
                        group = methods.get(first)
                    method = group.get(_text(node)) if group else None
                    # A different receiver requires autoderef or autoref. A trait
                    # method may win before reaching the inherent method.
                    if method and (not receiver or (method[1] and method[1] == _receiver(owner))):
                        module.calls[node.start_byte] = (owner.start_byte, method[0])
                else:
                    module.calls[node.start_byte] = (owner.start_byte, parts)
    return module


def rust_targets(
    path: str,
    occupied: Callable[[str], bool],
    module: RustModule,
    load: Callable[[str], RustModule | None],
    dependencies: set[str],
) -> dict[int, str]:
    """Require one conventional crate root and prove both branches via literal mod items."""
    if not module.calls:
        return {}
    source = Path(path)
    candidates = {
        (parent / filename).as_posix()
        for parent in source.parents
        for filename in ("lib.rs", "main.rs")
    }
    dependencies.update(candidates)
    roots = [p for p in candidates if occupied(p)]
    if len(roots) != 1:
        return {}
    entry = Path(roots[0])
    directory = entry.parent
    caller = source.relative_to(directory).parts[:-1]
    if source != entry and source.name != "mod.rs":
        caller = (*caller, source.stem)

    @cache
    def child_path(prefix: tuple[str, ...]) -> str | None:
        child = directory.joinpath(*prefix)
        choices = (f"{child.as_posix()}.rs", (child / "mod.rs").as_posix())
        dependencies.update(choices)
        matches = [p for p in choices if occupied(p)]
        return matches[0] if len(matches) == 1 else None

    @cache
    def visit(parts: tuple[str, ...]) -> str | None:
        current = entry.as_posix()
        for i, child in enumerate(parts):
            parent = load(current)
            if not parent or child not in parent.children:
                return None
            if not (found := child_path(parts[: i + 1])):
                return None
            current = found
        return current

    if visit(caller) != path:
        return {}

    @cache
    def resolve(parts: tuple[str, ...], field_call: bool) -> str | None:
        context = caller
        # Bound cyclic exports and long chains without recursive traversal.
        for _ in range(_MAX_EXPORTS + 1):
            if parts[0] == "crate":
                context = ()
            elif parts[0] not in {"self", "super"} and context:
                # Bare use paths depend on the edition outside the crate root.
                return None
            tail = parts[1:] if parts[0] in {"crate", "self"} else parts
            while context and tail and tail[0] == "super":
                context, tail = context[:-1], tail[1:]
            if not tail or tail[0] == "super":
                return None
            destination = visit(context)
            if not destination or not (target := load(destination)):
                return None
            if parts[0] not in {"crate", "self", "super"} and parts[0] not in target.children:
                return None
            for i, name in enumerate(tail):
                if i == len(tail) - 1:
                    if field_call:
                        return None
                    if symbol := target.functions.get(name):
                        return symbol if destination != path else None
                elif name in target.children:
                    context = (*context, name)
                    destination = child_path(context)
                    if not destination or not (target := load(destination)):
                        return None
                    continue
                elif i == len(tail) - 2 and (method := target.associated.get((name, tail[-1]))):
                    # Autoref can select a by-value trait method first.
                    if field_call and method[1] != "value":
                        return None
                    return method[0] if destination != path else None
                export = target.exports.get(name)
                if not export or not (expanded := _expand(export, tail[i + 1 :])):
                    return None
                parts = expanded
                break
        return None

    targets: dict[int, str] = {}
    for site, (_, target) in module.calls.items():
        if isinstance(target, str):
            targets[site] = target
        elif resolved := resolve(target, site in module.field_calls):
            targets[site] = resolved
    return targets
