"""Batch-local evidence for direct function and receiver calls within a Go package."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from tree_sitter import Node, Tree

from synapse.core.models import Symbol, SymbolKind

# Go 1.26 internal/syslist.KnownOS and KnownArch include retired targets.
_PLATFORM = re.compile(
    r"_(?:aix|android|darwin|dragonfly|freebsd|hurd|illumos|ios|js|linux|nacl|netbsd|openbsd|"
    r"plan9|solaris|wasip1|windows|zos|386|amd64|amd64p32|arm|armbe|arm64|arm64be|loong64|"
    r"mips|mipsle|mips64|mips64le|mips64p32|mips64p32le|ppc|ppc64|ppc64le|riscv|riscv64|"
    r"s390|s390x|sparc|sparc64|wasm)$"
)


def package_member(name: str) -> bool:
    return (
        name.endswith(".go") and not name.startswith((".", "_")) and not name.endswith("_test.go")
    )


@dataclass(slots=True)
class PackageFile:
    name: str
    conditional: bool
    declarations: dict[str, str | None]
    calls: set[int] = field(default_factory=set)
    receiver_calls: dict[int, str] = field(default_factory=dict)


# A binding anywhere in one of these scopes blocks the whole scope. Cases
# without their own entry here conservatively block the containing switch.
_SCOPES = {
    "block",
    "if_statement",
    "for_statement",
    "expression_switch_statement",
    "type_switch_statement",
    "communication_case",
    "func_literal",
    "method_declaration",
}


def _receiver_calls(
    captures: Sequence[tuple[int, dict[str, list[Node]]]],
    member: PackageFile,
) -> set[int]:
    """Collect direct methods and unshadowed selectors on their named receivers."""
    methods: set[int] = set()
    receivers: dict[int, tuple[bytes, str]] = {}
    for _, match in captures:
        if receiver := match.get("package.receiver"):
            method = match["package.method"][0]
            methods.add(method.start_byte)
            name = receiver[0].child_by_field_name("name")
            body = method.child_by_field_name("body")
            if body and name and name.text and name.text != b"_":
                base = (match["package.base"][0].text or b"").decode("utf8", "replace")
                receivers[body.id] = (name.text, base)

    if not receivers:
        return methods
    names = {name for name, _ in receivers.values()}
    shadows: set[tuple[int, bytes]] = set()
    selectors: list[tuple[Node, Node]] = []
    for _, match in captures:
        if (operands := match.get("package.operand")) and operands[0].text in names:
            selectors.append((operands[0], match["package.selected"][0]))
        for binding in match.get("shadow", ()):
            binding_name = binding.text or b""
            if binding_name not in names:
                continue
            parent = binding.parent
            while parent and parent.type not in _SCOPES:
                parent = parent.parent
            # The receiver declaration itself is outside the body block.
            if parent and parent.type != "method_declaration":
                shadows.add((parent.id, binding_name))

    for operand, selected in selectors:
        name_bytes = operand.text or b""
        parent = operand.parent
        while parent:
            if parent.type == "func_literal" or (parent.id, name_bytes) in shadows:
                break
            # The receiver is in scope in the body, never in the signature.
            if info := receivers.get(parent.id):
                if info[0] == name_bytes:
                    target = (selected.text or b"").decode("utf8", "replace")
                    member.receiver_calls[selected.start_byte] = f"{info[1]}.{target}"
                break
            parent = parent.parent
    return methods


def package_file(
    language: str,
    path: Path,
    source: bytes,
    tree: Tree,
    symbols: Sequence[Symbol],
    captures: Sequence[tuple[int, dict[str, list[Node]]]],
) -> PackageFile | None:
    if language != "go" or not package_member(path.name) or tree.root_node.has_error:
        return None
    packages = [s for s in symbols if s.kind == SymbolKind.PACKAGE]
    if len(packages) != 1 or packages[0].name == "_":
        return None
    stem = path.name.partition(".")[0].removesuffix("_test")
    conditional = bool(
        _PLATFORM.search(stem)
        or re.search(rb"//\s*(?:go:build|\+build)", source)
        or any(
            s.kind == SymbolKind.IMPORT and (s.name in ('"C"', "`C`") or "\\" in s.name)
            for s in symbols
        )
    )
    # const_spec names after the first do not all have symbol rows.
    declarations: dict[str, str | None] = {
        (node.text or b"").decode("utf8", "replace"): None
        for _, match in captures
        for node in match.get("package.constant", ())
    }
    for _, match in captures:
        for path_node in match.get("package.import", ()):
            path_text = (path_node.text or b"").decode("utf8", "replace")[1:-1]
            declarations[path_text.rpartition("/")[2]] = None
    member = PackageFile(packages[0].name, conditional, declarations)
    methods = _receiver_calls(captures, member) if not conditional else set()
    owners = {node.start_byte for _, match in captures for node in match.get("package.owner", ())}
    for symbol in symbols:
        if symbol.container_id != packages[0].id or symbol.kind == SymbolKind.IMPORT:
            continue
        name = symbol.name
        # T. records whether the package has a unique, unconditional defined
        # type T. Aliases and conditional declarations veto competing owners.
        if symbol.native_kind in ("type_spec", "type_alias"):
            key = f"{name}."
            defined = symbol.start_byte in owners and symbol.kind != SymbolKind.INTERFACE
            declarations[key] = (
                symbol.id if defined and not conditional and key not in declarations else None
            )
        if symbol.kind == SymbolKind.METHOD:
            key = (symbol.qualified_name or "").partition(".")[2]
            eligible = symbol.start_byte in methods and name != "_" and key not in declarations
            declarations[key] = symbol.id if eligible else None
            continue
        if (
            not conditional
            and symbol.kind == SymbolKind.FUNCTION
            and name not in declarations
            and name not in ("init", "_")
        ):
            declarations[name] = symbol.id
        else:
            declarations[name] = None
    return member


def package_targets(members: Sequence[PackageFile | None]) -> dict[str, str]:
    """Fail closed for incomplete directories and ambiguous package membership."""
    if len({m.name for m in members if m and not m.conditional}) != 1:
        return {}
    targets: dict[str, str | None] = {}
    for member in members:
        if member is None:
            return {}
        for name, target in member.declarations.items():
            targets[name] = None if name in targets else target
    result: dict[str, str] = {}
    for key, target in targets.items():
        if target is None or key.endswith("."):
            continue
        owner, dot, _ = key.partition(".")
        if dot and not targets.get(f"{owner}."):
            continue
        result[key] = target
    return result
