"""Bind static JVM instructions to unambiguous declarations and source lines."""

from collections.abc import Mapping
from functools import cache
from pathlib import Path
from zipfile import ZipFile

from tree_sitter import Node, Parser

from synapse.core.languages import get_installed_language
from synapse.core.semantics.evidence import Evidence, Location, Snapshot
from synapse.core.semantics.jvm_build import JvmBuild


def functions(file: str, data: bytes) -> list[tuple[Node, Location]]:
    kotlin = file.endswith(".kt")
    tree = Parser(get_installed_language("kotlin" if kotlin else "java")).parse(data)
    result = []
    for node in tree.root_node.named_children:
        if kotlin:
            if node.type != "function_declaration":
                continue
            names = [n for n in node.named_children if n.type == "simple_identifier"]
            receiver = node.child_by_field_name("receiver")
            # The grammar also accepts a receiver without its required separator.
            if receiver and not any(child.type == "." for child in node.children):
                continue
            if len(names) == 1 and not node.has_error:
                result.append((node, names[0]))
        elif node.type == "class_declaration" and (body := node.child_by_field_name("body")):
            for method in body.named_children:
                if method.type == "method_declaration" and (
                    name := method.child_by_field_name("name")
                ):
                    result.append((method, name))
    return [
        (n, Location(file, t.start_byte, t.end_byte, (t.start_point.row + 1,))) for n, t in result
    ]


def _call_name(node: Node) -> bool:
    parent = node.parent
    if not parent:
        return False
    if parent.type == "method_invocation":
        return node == parent.child_by_field_name("name")
    if parent.type == "navigation_suffix":
        expression = parent.parent
        if not expression or expression.named_children[-1] != parent:
            return False
        node, parent = expression, expression.parent
    return bool(parent and parent.type == "call_expression" and parent.named_children[0] == node)


def static_calls(
    snap: Snapshot, sources: Mapping[str, bytes], model: JvmBuild, jars: list[Path], raw: bytes
) -> dict[tuple[str, int], tuple[Evidence, ...]]:
    rows = raw.decode().splitlines()
    if not rows or rows.pop() != "done":
        raise ValueError("Incomplete JVM instruction stream")
    classes = set()
    for i, jar in enumerate(jars):
        with ZipFile(jar) as archive:
            for name in archive.namelist():
                if name.endswith(".class"):
                    if name.startswith("META-INF/versions/"):
                        name = name.split("/", 3)[-1]
                    classes.add((f"j{i}", name[:-6]))
    declarations: dict[tuple[str, str, str, str], Location] = {}
    calls = []

    @cache
    def members(file: str) -> list[tuple[Node, Location]]:
        return functions(file, sources[file])

    for row in rows:
        index, cls, *rest = row.split("\t")
        module = "m" + index
        if not rest:
            classes.add((module, cls))
            continue
        filename, name, desc, line, *target = rest
        key = (module, cls, name, desc)
        if target:
            owner_class, method, descriptor = target
            calls.append((key, int(line), owner_class, method, descriptor))
            continue
        files = [p for p in model.units[int(index)].sources if Path(p).name == filename]
        if len(files) != 1:
            continue
        file = files[0]
        matches = [
            loc
            for node, loc in members(file)
            if node.start_point.row < int(line) <= node.end_point.row + 1
            and sources[file][loc.start : loc.end] == name.encode()
        ]
        if len(matches) == 1:
            declarations[key] = matches[0]

    batch: dict[tuple[str, int], tuple[Evidence, ...]] = {}
    for key, number, cls, name, desc in calls:
        owner = declarations.get(key)
        if not owner:
            continue
        module = key[0]
        paths = (module, *model.units[int(module[1:])].classpath)
        origins = [p for p in paths if (p, cls) in classes]
        if len(origins) != 1 or not (dest := declarations.get((origins[0], cls, name, desc))):
            continue
        node = next(n for n, loc in members(owner.file) if loc == owner)
        pending = [node]
        sites = []
        while pending:
            n = pending.pop()
            if n.start_point.row < number <= n.end_point.row + 1:
                if (
                    n.type in ("simple_identifier", "identifier")
                    and n.text == name.encode()
                    and _call_name(n)
                ):
                    sites.append(Location(owner.file, n.start_byte, n.end_byte, (number,)))
                pending.extend(n.named_children)
        if len(sites) == 1:
            site = sites[0]
            k = (owner.file, site.start)
            fact = Evidence(snap, site, "call", f"{cls}.{name}{desc}", (dest,), owner)
            batch[k] = (*batch.get(k, ()), fact)
    return batch
