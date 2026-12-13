"""Replay two offline C# probes against the raw Roslyn sites with gaps57."""

import re
import sqlite3
from collections import defaultdict
from functools import cache
from pathlib import Path
from unittest.mock import patch

import tree_sitter_c_sharp
from tree_sitter import Language, Node, Parser

from research.navigation import gaps57


def source(node: Node | None) -> str:
    return (node.text or b"").decode() if node else ""


def field(node: Node, name: str) -> str:
    return source(node.child_by_field_name(name))


def enclosing(node: Node | None, kind: str) -> Node | None:
    while node and node.type != kind:
        if node.type in (
            "lambda_expression",
            "local_function_statement",
            "anonymous_method_expression",
        ):
            return None
        node = node.parent
    return node


def fixed_parameters(method: Node) -> list[Node] | None:
    params = method.child_by_field_name("parameters")
    if not params or params.has_error or any(c.type == "params" for c in params.children):
        return None
    if any(p.type != "parameter" or "=" in source(p) for p in params.named_children):
        return None
    return params.named_children


def partial_owner(method: Node) -> list[str]:
    parts = []
    node = method.parent
    while node and node.type == "declaration_list" and (owner := node.parent):
        if owner.type != "class_declaration":
            break
        if not re.fullmatch(
            r"(?:(?:public|internal|private) )?(?:static )?partial class \w+"
            r"(?: : I(?:Async)?Disposable)?",
            " ".join(source(owner).partition("{")[0].split()),
        ):
            return []
        parts.append(field(owner, "name"))
        node = owner.parent
    return parts


def shadowed(caller: Node, name: str) -> bool:
    # Conservatively reject escaped identifiers and any declaration in this method.
    if re.search(r"\\[uU]", source(caller)):
        return True
    stack = [caller]
    while stack:
        node = stack.pop()
        if field(node, "name").lstrip("@") == name and node.type != "member_access_expression":
            return True
        stack.extend(node.named_children)
    return False


def partial(caller: Node, function: Node, args: list[Node], method: Node) -> bool:
    """A cross-part private static generic helper, including explicit ref arguments."""
    owner = partial_owner(caller)
    if not owner or owner != partial_owner(method) or function.type != "generic_name":
        return False
    name = field(method, "name")
    if shadowed(caller, name):
        return False
    mods = {source(c) for c in method.children if c.type == "modifier"}
    types = method.child_by_field_name("type_parameters")
    params = fixed_parameters(method)
    return (
        mods == {"private", "static"}
        and types is not None
        and function.named_children[-1].named_child_count == types.named_child_count
        and params is not None
        and len(params) == len(args)
        and all(
            [source(c) for c in p.children if c.type == "modifier"]
            == [c.type for c in a.children if c.type in ("in", "ref", "out")]
            for p, a in zip(params, args, strict=True)
        )
    )


def overload(
    caller: Node,
    function: Node,
    args: list[Node],
    methods: list[Node],
    bases: dict[str, str],
) -> int | None:
    """Targeted experiment on a simple typed receiver parameter and a closed overload set."""
    if (
        function.type != "member_access_expression"
        or not methods
        or not field(function, "name").isidentifier()
    ):
        return None
    receiver = field(function, "expression")
    owner = enclosing(methods[0], "class_declaration")
    params = caller.child_by_field_name("parameters")
    if (
        not owner
        or not params
        or not any(
            field(p, "name") == receiver and field(p, "type") == field(owner, "name")
            for p in params.named_children
        )
    ):
        return None
    viable = []
    for i, method in enumerate(methods):
        formal = fixed_parameters(method)
        if formal is None:
            return None
        if len(formal) == len(args):
            if field(method, "type_parameters"):
                return None
            viable.append((i, field(formal[0], "type").rstrip("?")))
    if len(viable) == 1:
        return viable[0][0]
    if len(args) != 1 or not viable:
        return None
    name = source(args[0])
    body = caller.parent
    if not body or not name.isidentifier() or shadowed(caller, name):
        return None
    props = [
        field(p, "type").rstrip("?")
        for p in body.named_children
        if p.type == "property_declaration" and field(p, "name") == name
    ]
    if len(props) != 1:
        return None
    chain = set()
    current = props[0]
    while current and current not in chain:
        chain.add(current)
        current = bases.get(current, "")
    matches = [i for i, typ in viable if typ in chain]
    return matches[0] if len(matches) == 1 else None


def candidates(db: sqlite3.Connection, root: Path) -> list[tuple[str, str]]:
    parser = Parser(Language(tree_sitter_c_sharp.language()))

    @cache
    def tree(file: str) -> Node:
        return parser.parse((root / file).read_bytes()).root_node

    def declaration(row: sqlite3.Row) -> Node:
        start = row["start_byte"]
        node = enclosing(
            tree(row["file_path"]).descendant_for_byte_range(start, start), "method_declaration"
        )
        if not node or node.start_byte != start:
            raise ValueError(row["id"])
        return node

    members: dict[str, list[sqlite3.Row]] = defaultdict(list)
    bases = {}
    for row in db.execute("SELECT * FROM symbols WHERE language='csharp' AND kind != 'import'"):
        members[row["qualified_name"]].append(row)
        if (
            row["kind"] == "class"
            and row["qualified_name"].startswith("Scriban.Syntax.")
            and (base := re.search(r" : (\w+)", row["signature"] or ""))
        ):
            bases[row["name"]] = base[1]
    result = []
    for row in db.execute("""
        SELECT r.id, r.to_name, r.start_line, r.start_byte_col,
               c.file_path, c.qualified_name, c.start_byte
        FROM relations r JOIN symbols c ON c.id=r.from_symbol_id
        WHERE r.kind='references' AND r.usage_kind='invocation' AND c.language='csharp'
        AND r.resolution NOT IN ('exact','scoped') AND c.kind='method'
    """):
        name = row["to_name"]
        owner = row["qualified_name"].rpartition(".")[0]
        own = members.get(f"{owner}.{name}", [])
        targets = {"Write": "Scriban.ScriptPrinter", "ToObject": "Scriban.TemplateContext"}
        other = members.get(f"{targets[name]}.{name}", []) if name in targets else []
        across = (
            len(own) == 1
            and own[0]["kind"] == "method"
            and own[0]["file_path"] != row["file_path"]
            and f"{owner}.@{name}" not in members
        )
        if not across and not other:
            continue
        point = row["start_line"] - 1, row["start_byte_col"] - 1
        leaf = tree(row["file_path"]).descendant_for_point_range(point, point)
        call = enclosing(leaf, "invocation_expression")
        caller = enclosing(call, "method_declaration")
        if not call or call.has_error or not caller or caller.start_byte != row["start_byte"]:
            continue
        function = call.child_by_field_name("function")
        arguments = call.child_by_field_name("arguments")
        if not function or not arguments or not arguments.named_children:
            continue
        args = arguments.named_children
        if any(a.type != "argument" or field(a, "name") for a in args):
            continue
        if across and partial(caller, function, args, declaration(own[0])):
            result.append((own[0]["id"], row["id"]))
        elif other:
            pick = overload(caller, function, args, [declaration(r) for r in other], bases)
            if pick is not None:
                result.append((other[pick]["id"], row["id"]))
    return result


if __name__ == "__main__":
    with patch.object(gaps57, "candidates", candidates):
        gaps57.main()
