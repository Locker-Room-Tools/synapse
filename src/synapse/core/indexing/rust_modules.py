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
    # Site byte -> (caller byte, same-impl method ID or free function path).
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


def _methods(
    root: Node, symbols: Sequence[Symbol], types: set[str]
) -> dict[tuple[int, str], tuple[str, str | None]]:
    ids = {s.start_byte: s.id for s in symbols if s.kind == SymbolKind.METHOD}
    methods: dict[tuple[int, str], tuple[str, str | None]] = {}
    for impl in root.named_children:
        if impl.type != "impl_item" or impl.child_by_field_name("trait") or not _safe(impl):
            continue
        owner = impl.child_by_field_name("type")
        if owner and owner.type == "generic_type":
            owner = owner.child_by_field_name("type")
        body = impl.child_by_field_name("body")
        if not body or not owner or owner.type != "type_identifier" or _text(owner) not in types:
            continue
        seen: set[str] = set()
        for item in body.named_children:
            name = _text(item.child_by_field_name("name")).removeprefix("r#")
            key = impl.id, name
            if name in seen:
                methods.pop(key, None)
            elif item.start_byte in ids and _safe(item):
                methods[key] = (ids[item.start_byte], _receiver(item))
            seen.add(name)
    return methods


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
    types: set[str] = set()
    child_exports: set[str] = set()
    for item in tree.root_node.named_children:
        if item.type == "use_declaration":
            argument = item.child_by_field_name("argument")
            if not argument or _text(argument).count("{") > 32:
                return None
            visible = any(
                n.type == "visibility_modifier" and _text(n) in {"pub", "pub(crate)"}
                for n in item.named_children
            )
            safe = _safe(item)
            for alias, path in _imports(argument):
                if not _PATH.fullmatch(path) or not alias.isidentifier():
                    return None
                parts = tuple(path.split("::"))
                if parts[-1] == "self":
                    # Grouped self imports bind a type namespace name, never a value.
                    if len(parts) < 2:
                        return None
                    names[parts[-2] if alias == "self" else alias] += 1
                    continue
                names[alias] += 1
                if safe and parts[0] in {"crate", "super", "self"}:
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
            types.add(name)
        elif item.type == "function_item" and _safe(item) and item.start_byte in declarations:
            module.functions[name] = declarations[item.start_byte].id

    for name, count in names.items():
        if count > 1:
            imports.pop(name, None)
            module.functions.pop(name, None)
            types.discard(name)
            if count != 2 or name not in module.children or name not in child_exports:
                module.exports.pop(name, None)
                module.children.discard(name)

    methods = _methods(tree.root_node, symbols, types)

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
            if receiver:
                value = parent.child_by_field_name("value")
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
            inherent = receiver or (first == "Self" and len(rest) == 1)
            if inherent:
                parts = ()
            elif first in module.exports and not rest:
                parts = ("self", first)
            elif first in imports:
                parts = (*imports[first], *rest)
            elif first in {"crate", "super", "self"}:
                parts = (first, *rest)
            elif first in module.children and rest:
                parts = ("self", first, *rest)
            else:
                continue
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
                if inherent:
                    impl = owner.parent.parent if owner.parent else None
                    method = methods.get((impl.id, _text(node))) if impl else None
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
    def visit(parts: tuple[str, ...]) -> str | None:
        current = entry.as_posix()
        prefix = directory
        for child in parts:
            parent = load(current)
            if not parent or child not in parent.children:
                return None
            prefix /= child
            choices = (f"{prefix.as_posix()}.rs", (prefix / "mod.rs").as_posix())
            dependencies.update(choices)
            matches = [p for p in choices if occupied(p)]
            if len(matches) != 1:
                return None
            current = matches[0]
        return current

    if visit(caller) != path:
        return {}

    @cache
    def resolve(parts: tuple[str, ...]) -> str | None:
        context = caller
        # Bound cyclic exports and long chains without recursive traversal.
        for _ in range(_MAX_EXPORTS + 1):
            prefix = () if parts[0] == "crate" else context
            tail = parts[1:] if parts[0] in {"crate", "self"} else parts
            while prefix and tail and tail[0] == "super":
                prefix, tail = prefix[:-1], tail[1:]
            if not tail or tail[0] == "super":
                return None
            context = (*prefix, *tail[:-1])
            destination = visit(context)
            if not destination or not (target := load(destination)):
                return None
            if symbol := target.functions.get(tail[-1]):
                return symbol if destination != path else None
            export = target.exports.get(tail[-1])
            if not export:
                return None
            # Bare use paths depend on the edition outside the crate root.
            if export[0] not in {"crate", "self", "super"} and (
                context or export[0] not in target.children
            ):
                return None
            parts = export
        return None

    targets: dict[int, str] = {}
    for site, (_, target) in module.calls.items():
        if isinstance(target, str):
            targets[site] = target
        elif resolved := resolve(target):
            targets[site] = resolved
    return targets
