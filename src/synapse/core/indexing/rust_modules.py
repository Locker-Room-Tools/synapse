"""Conservative Rust file modules and paths to free functions."""

import re
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from tree_sitter import Node, Tree

from synapse.core.models import Symbol, SymbolKind

MAX_RUST_MODULE_BYTES = 4 * 1024 * 1024


@dataclass(slots=True)
class RustModule:
    children: set[str] = field(default_factory=set)
    functions: dict[str, str] = field(default_factory=dict)
    calls: dict[int, tuple[int, tuple[str, ...]]] = field(default_factory=dict)


def _text(node: Node | None) -> str:
    return (node.text or b"").decode("utf8", "replace") if node else ""


def _safe(item: Node) -> bool:
    attributes = item.child_by_field_name("attributes")
    return not attributes or all(
        _text(attr)
        in {"#[inline]", "#[inline(always)]", "#[inline(never)]", "#[cold]", "#[track_caller]"}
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
    for item in tree.root_node.named_children:
        if item.type == "use_declaration":
            argument = item.child_by_field_name("argument")
            if not argument or _text(argument).count("{") > 32:
                return None
            for alias, path in _imports(argument):
                if not _PATH.fullmatch(path) or not alias.isidentifier() or alias == "self":
                    return None
                names[alias] += 1
                parts = tuple(path.split("::"))
                if _safe(item) and parts[0] in {"crate", "super", "self"}:
                    imports[alias] = parts
            continue
        name = _text(item.child_by_field_name("name")).removeprefix("r#")
        names[name] += 1
        if item.type == "mod_item":
            if "path" in _text(item.child_by_field_name("attributes")):
                return None
            if _safe(item) and not item.child_by_field_name("body"):
                module.children.add(name)
        elif item.type == "function_item" and _safe(item) and item.start_byte in declarations:
            module.functions[name] = declarations[item.start_byte].id

    for name, count in names.items():
        if count > 1:
            imports.pop(name, None)
            module.functions.pop(name, None)
            module.children.discard(name)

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
            if parent.type == "scoped_identifier":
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
            if first in imports:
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
                if parent.type in {"function_item", "trait_item", "impl_item"}:
                    if (
                        not _safe(parent)
                        or parent.id in barriers
                        or first in shadows.get(parent.id, ())
                    ):
                        break
                    if owner is None and parent.type == "function_item":
                        owner = parent.start_byte
                parent = parent.parent
            else:
                if owner is not None:
                    module.calls[node.start_byte] = (owner, parts)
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
    targets: dict[int, str] = {}
    for site, (_, parts) in module.calls.items():
        prefix = () if parts[0] == "crate" else caller
        tail = parts[1:] if parts[0] != "super" else parts
        while prefix and tail and tail[0] == "super":
            prefix, tail = prefix[:-1], tail[1:]
        if not tail or tail[0] == "super":
            continue
        destination = visit((*prefix, *tail[:-1]))
        if (
            destination
            and destination != path
            and (target := load(destination))
            and (symbol := target.functions.get(tail[-1]))
        ):
            targets[site] = symbol
    return targets
