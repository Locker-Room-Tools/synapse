"""Offline probe for Rust self fields and Go package function results."""

import argparse
import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from tree_sitter import Node, Parser

from research.navigation.compilers.go_package import build_constrained
from research.navigation.flows52 import compiler_graph, replay
from research.navigation.flows53 import CompilerGraph
from synapse.core.indexing import index_workspace
from synapse.core.languages import get_installed_language
from synapse.core.workspace import db_file_path

type Site = tuple[str, int, int]
type Proposals = dict[Site, tuple[sqlite3.Row, sqlite3.Row]]


def field(node: Node | None, key: str) -> Node | None:
    return node.child_by_field_name(key) if node else None


def name(node: Node | None) -> str:
    return node.text.decode() if node and node.text else ""


def rust_type(node: Node | None) -> str:
    while node and node.type in {"reference_type", "generic_type"}:
        node = field(node, "type")
    return name(node) if node and node.type == "type_identifier" else ""


def proposals(root: Path, db: sqlite3.Connection, language: str) -> Proposals:
    parser = Parser(get_installed_language(language))
    trees = {
        row[0]: parser.parse((root / row[0]).read_bytes()).root_node
        for row in db.execute(
            "SELECT DISTINCT file_path FROM symbols WHERE language=?", (language,)
        )
    }
    conditional = {
        path
        for path, tree in trees.items()
        if language == "go"
        and (path.endswith("_test.go") or build_constrained(Path(path), tree.text or b""))
    }
    declarations: dict[str, Node] = {}
    owners: dict[str, str] = {}
    methods: dict[tuple[str, str, str], list[sqlite3.Row]] = defaultdict(list)
    # shortcut: literal owners miss blanket trait impls, resolve before production use.
    traits: set[tuple[str, str]] = set()
    structs: dict[str, list[str]] = defaultdict(list)
    fields: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for row in db.execute(
        "SELECT * FROM symbols WHERE language=? AND kind IN ('struct','method','function')",
        (language,),
    ):
        path, key = row["file_path"], row["id"]
        end = row["end_byte"]
        node = trees[path].named_descendant_for_byte_range(end - 1, end)
        while node and node.type != row["native_kind"]:
            node = node.parent
        if not node or node.end_byte != end or node.has_error:
            continue
        if path not in conditional:
            declarations[key] = node
        if language == "go":
            if node.type == "method_declaration":
                methods[str(Path(path).parent), *row["qualified_name"].rsplit(".", 1)].append(row)
        elif node.type == "struct_item" and node.parent == trees[path]:
            owner = row["name"]
            structs[owner].append(path)
            body = field(node, "body")
            params = field(node, "type_parameters")
            generic = {name(field(p, "name")) for p in params.named_children} if params else set()
            for item in body.named_children if body else []:
                typ = rust_type(field(item, "type"))
                if typ and typ not in generic:
                    fields[path, owner, name(field(item, "name"))].append(typ)
        elif node.type == "function_item" and node.parent:
            impl = node.parent.parent
            if not impl or impl.type != "impl_item" or impl.parent != trees[path]:
                continue
            owner = rust_type(field(impl, "type"))
            parameters = field(node, "parameters")
            if not parameters or not any(p.type == "self_parameter" for p in parameters.children):
                continue
            owners[key] = owner
            if field(impl, "trait"):
                traits.add((owner, row["name"]))
            else:
                methods[path, owner, row["name"]].append(row)

    calls: dict[Site, sqlite3.Row] = {}
    weak: dict[Site, sqlite3.Row] = {}
    for row in db.execute(
        """
        SELECT r.*, c.qualified_name FROM relations r JOIN symbols c ON c.id=r.from_symbol_id
        WHERE r.kind='references' AND c.language=? AND c.kind IN ('method','function')
    """,
        (language,),
    ):
        site = row["from_file_path"], row["start_line"], row["start_byte_col"]
        if row["resolution"] not in ("exact", "scoped"):
            weak[site] = row
        elif row["usage_kind"] == "invocation":
            calls[site] = row

    result: Proposals = {}
    for site, relation in weak.items():
        path, line, col = site
        point = line - 1, col - 1
        method = trees[path].named_descendant_for_point_range(point, point)
        if not method or method.type != "field_identifier" or not method.parent:
            continue
        expression = method.parent
        call = expression.parent
        if not call or call.type != "call_expression" or field(call, "function") != expression:
            continue
        caller = relation["from_symbol_id"]
        parent = call.parent
        while parent and parent.type not in {
            "function_item",
            "closure_expression",
            "function_declaration",
            "method_declaration",
            "func_literal",
        }:
            parent = parent.parent
        if not parent or parent != declarations.get(caller):
            continue
        if language == "go":
            factory = field(field(expression, "operand"), "function")
            if not factory or factory.type != "identifier":
                continue
            start = factory.start_point
            proven = calls.get((path, start.row + 1, start.column + 1))
            if not proven or proven["from_symbol_id"] != caller:
                continue
            function = declarations.get(proven["to_symbol_id"])
            if not function or function.type != "function_declaration":
                continue
            output = field(function, "result")
            if not output or output.type != "type_identifier" or field(function, "type_parameters"):
                continue
            package = relation["qualified_name"].split(".")[0]
            options = methods[str(Path(path).parent), f"{package}.{name(output)}", name(method)]
        else:
            chain = []
            value = field(expression, "value")
            while value and value.type == "field_expression":
                chain.append(name(field(value, "field")))
                value = field(value, "value")
            if not chain or not value or value.type != "self" or caller not in owners:
                continue
            file, owner = path, owners[caller]
            options = []
            while chain:
                types = fields[file, owner, chain.pop()]
                if len(types) != 1 or len(structs[types[0]]) != 1:
                    break
                owner = types[0]
                file = structs[owner][0]
            else:
                if (owner, name(method)) not in traits:
                    options = methods[file, owner, name(method)]
        if len(options) == 1 and options[0]["file_path"] not in conditional:
            result[site] = relation, options[0]
    return result


def measure(root: Path, sites: Path, language: str) -> None:
    stats = index_workspace(root, force=True)
    if stats.failed_files:
        raise ValueError("Incomplete index")
    data = CompilerGraph()
    with closing(sqlite3.connect(db_file_path(root))) as db:
        db.row_factory = sqlite3.Row
        selected = proposals(root, db, language)
        symbols = {row["id"]: row for row in db.execute("SELECT * FROM symbols")}
        if language == "go":
            data.graph = compiler_graph(sites)
        else:
            data.load(root, sites, language)
        labels = {}
        for record in map(json.loads, sites.read_text().splitlines()):
            site = tuple(record["site"])
            if site in labels:
                raise ValueError("Duplicate label")
            labels[site] = record
        scores: Counter[str] = Counter()
        for key, (relation, target) in selected.items():
            caller = symbols[relation["from_symbol_id"]]
            label = labels.get(key)
            if not label:
                scores["unlabelled"] += 1
                continue
            if language == "go":
                call = label["compiler"]
                hit = (
                    call
                    and call["Caller"] == caller["start_byte"]
                    and call["Target"]
                    == {"File": target["file_path"], "Offset": target["start_byte"]}
                )
            else:
                hit = all(
                    label[role] and data.identify(row) == data.rust_node(label[role])
                    for role, row in (("caller", caller), ("target", target))
                )
            scores["match" if hit else "unsupported"] += 1

        def run() -> list[dict[str, Any]]:
            with patch("research.navigation.flows52.index_workspace", return_value=stats):
                return replay(
                    root, data.graph, None, identify=data.identify if language == "rust" else None
                )

        before = run()
        db.executemany(
            """
            UPDATE relations SET to_symbol_id=?,resolution='scoped',usage_kind='invocation',
                                 confidence='medium' WHERE id=?
        """,
            [(t["id"], r["id"]) for r, t in selected.values()],
        )
        db.commit()
        after = run() if selected else before
    changes: Counter[str] = Counter()
    for a, b in zip(before, after, strict=True):
        if a["pair"] != b["pair"]:
            raise ValueError("Mismatched tasks")
        if a["status"] != b["status"]:
            changes[f"{a['status']} -> {b['status']}"] += 1
    print(
        json.dumps(
            dict(
                project=root.name,
                language=language,
                scores=scores,
                tasks=len(before),
                changes=changes,
                before=Counter(r["status"] for r in before),
                savings=sum(a["tokens"] - b["tokens"] for a, b in zip(before, after, strict=True)),
            )
        )
    )


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("language", choices=("rust", "go"))
    cli.add_argument("root", type=Path)
    cli.add_argument("sites", type=Path)
    args = cli.parse_args()
    with (
        TemporaryDirectory(dir=os.getenv("SYNAPSE_DATA_DIR")) as work,
        patch.dict(os.environ, SYNAPSE_DATA_DIR=work, SYNAPSE_NO_IGNORE_BOOTSTRAP="1"),
    ):
        measure(args.root.resolve(), args.sites, args.language)


if __name__ == "__main__":
    main()
