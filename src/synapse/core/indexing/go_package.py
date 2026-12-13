"""Batch-local evidence for unqualified calls between Go package files."""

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
    for symbol in symbols:
        if symbol.container_id != packages[0].id or symbol.kind in (
            SymbolKind.METHOD,
            SymbolKind.IMPORT,
        ):
            continue
        name = symbol.name
        if (
            not conditional
            and symbol.kind == SymbolKind.FUNCTION
            and name not in declarations
            and name not in ("init", "_")
        ):
            declarations[name] = symbol.id
        else:
            declarations[name] = None
    return PackageFile(packages[0].name, conditional, declarations)


def package_targets(members: Sequence[PackageFile | None]) -> dict[str, str]:
    """Fail closed for incomplete directories and ambiguous package membership."""
    if len(members) < 2 or len({m.name for m in members if m and not m.conditional}) != 1:
        return {}
    targets: dict[str, str | None] = {}
    for member in members:
        if member is None:
            return {}
        for name, target in member.declarations.items():
            targets[name] = None if name in targets else target
    return {name: target for name, target in targets.items() if target is not None}
