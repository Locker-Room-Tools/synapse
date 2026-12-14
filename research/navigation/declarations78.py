"""Offline inspection projection for frozen indexes. Never changes stored edges."""

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from tree_sitter import Parser

from research.benchmarks.trial import wire
from synapse.core.index import ReadProjections, SymbolIndex, hash_source
from synapse.core.languages import get_installed_language, to_treesitter_name
from synapse.core.models import Symbol
from synapse.core.navigation import estimate_tokens
from synapse.core.workspace import db_file_path

type Row = dict[str, Any]


def _eligible(target: Symbol) -> bool:
    if target.start_line != target.end_line:
        return False
    sig = target.signature or ""
    if target.language == "go":
        return target.native_kind in ("var_spec", "const_spec") and sig.startswith(
            target.name + " = "
        )
    return (
        target.language == "csharp"
        and target.native_kind == "field_declaration"
        and "const" in sig.split()
        and f" {target.name} = " in sig
    )


def _local(reads: ReadProjections, owner: Symbol, data: bytes, lines: list[int]) -> list[Symbol]:
    """Accept only a single bare use in the entire worker, in a narrow expression shape."""
    if not owner.container_id or owner.native_kind not in (
        "method_declaration",
        "function_declaration",
    ):
        return []
    body = data[owner.start_byte : owner.end_byte]
    if b"#" in body or b"\\u" in body or b"\\U" in body:
        return []
    text = body.decode()
    siblings = [
        s
        for s in reads.list_symbols_for_file(owner.file_path)
        if s.container_id == owner.container_id
    ]
    counts = Counter(s.name for s in siblings)
    root = None
    found = []
    for target in siblings:
        if counts[target.name] != 1 or not _eligible(target):
            continue
        uses = list(re.finditer(r"\b" + re.escape(target.name) + r"\b", text))
        if len(uses) != 1:
            continue
        if root is None:
            root = (
                Parser(get_installed_language(to_treesitter_name(owner.language)))
                .parse(data)
                .root_node
            )
        offset = owner.start_byte + len(text[: uses[0].start()].encode())
        node = root.descendant_for_byte_range(offset, offset + len(target.name.encode()))
        if (
            node is None
            or node.type != "identifier"
            or node.text != target.name.encode()
            or not lines[0] <= node.start_point.row + 1 <= lines[1]
        ):
            continue
        parent = node.parent
        if owner.language == "go":
            if not (
                parent
                and parent.type == "expression_list"
                and parent.parent
                and parent.parent.type == "return_statement"
            ):
                continue
        else:
            while parent and parent.type in (
                "binary_expression",
                "cast_expression",
                "parenthesized_expression",
            ):
                parent = parent.parent
            if not parent or parent.type != "argument":
                continue
        found.append(target)
    return found


def _verified(root: Path, reads: ReadProjections, path: str) -> bytes | None:
    try:
        data = (root / path).read_bytes()
    except OSError:
        return None
    return data if hash_source(data) == reads.content_hashes_by_path([path]).get(path) else None


def project(root: Path, raw: str, *, local: bool = True) -> str:
    page = json.loads(raw)
    entries = page.get("symbols", [])
    if not entries or "budget" not in page:
        return raw
    seen = {e["h"] for e in entries}
    added = set()
    with SymbolIndex(db_file_path(root), read_only=True).read_session() as reads:
        anchors = reads.get_symbols_by_handles(sorted(seen))
        for e in entries:
            owner = anchors.get(e["h"])
            src = e.get("src")
            if not owner or owner.language not in ("csharp", "go") or not src:
                continue
            data = _verified(root, reads, owner.file_path)
            if data is None:
                continue
            lo, hi = src["lines"]
            keys = [
                g[0]
                for g in e.get("refs_out", [])
                if g[0]
                and g[0] not in seen
                and any(
                    site[2] in ("exact", "scoped")
                    and site[4] == "member-access"
                    and lo <= site[1] <= hi
                    for site in g[4]
                )
            ]
            targets = [s for s in reads.get_symbols_by_handles(keys).values() if _eligible(s)]
            if local:
                targets.extend(_local(reads, owner, data, src["lines"]))
            for target in targets:
                if (
                    target.id in added
                    or target in anchors.values()
                    or target.file_path not in page["files"]
                ):
                    continue
                buf = (
                    data
                    if target.file_path == owner.file_path
                    else _verified(root, reads, target.file_path)
                )
                if buf is None:
                    continue
                text = buf.splitlines()[target.start_line - 1].decode().strip()
                if len(text) > 112 or not text.endswith(target.signature or ""):
                    continue
                e.setdefault("declarations", []).append(
                    dict(f=page["files"].index(target.file_path), l=target.start_line, text=text)
                )
                added.add(target.id)
                if len(added) == 2:
                    break
            if len(added) == 2:
                break
    if not added:
        return raw
    budget = page["budget"]
    budget["estimated_tokens"] = 0
    budget["estimated_tokens"] = estimate_tokens(wire(page))
    result = wire(page)
    return result if estimate_tokens(result) <= budget["budget_tokens"] else raw
