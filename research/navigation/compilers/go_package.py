"""Offline cross-file Go call experiment. Never write these edges to the index."""

import argparse
import re
from collections import Counter
from pathlib import Path

from tree_sitter import Parser, Query, QueryCursor

from research.navigation.compilers.rust_calls import Site
from synapse.core.indexing import parse_source
from synapse.core.languages import get_installed_language

# Go 1.26 internal/syslist.KnownOS and KnownArch include retired targets.
_PLATFORM = re.compile(
    r"_(?:aix|android|darwin|dragonfly|freebsd|hurd|illumos|ios|js|linux|nacl|netbsd|openbsd|"
    r"plan9|solaris|wasip1|windows|zos|386|amd64|amd64p32|arm|armbe|arm64|arm64be|loong64|"
    r"mips|mipsle|mips64|mips64le|mips64p32|mips64p32le|ppc|ppc64|ppc64le|riscv|riscv64|"
    r"s390|s390x|sparc|sparc64|wasm)$"
)
_DECLARATIONS = """
(package_clause (package_identifier) @package)
(import_spec path: (_) @import)
(function_declaration name: (identifier) @function)
(call_expression function: (identifier) @call)
(source_file (const_declaration (const_spec (identifier) @other)))
(source_file (var_declaration (var_spec name: (identifier) @other)))
(source_file (var_declaration (var_spec_list (var_spec name: (identifier) @other))))
(source_file (type_declaration [(type_spec name: (_) @other) (type_alias name: (_) @other)]))
"""
type Edge = tuple[str, int, str, int]  # name, caller byte, target file, target name byte


def build_constrained(path: Path, source: bytes) -> bool:
    """The offline index has no active GOOS, GOARCH or build tags."""
    return bool(
        _PLATFORM.search(path.name.partition(".")[0])
        or re.search(rb"//\s*(?:go:build|\+build)", source)
    )


def candidates(root: Path) -> dict[Site, Edge]:
    """Consider one package directory independently of the compiler's active file list."""
    grammar = get_installed_language("go")
    parser = Parser(grammar)
    query = Query(grammar, _DECLARATIONS)
    packages: set[bytes | None] = set()
    sources: dict[Path, tuple[bytes, set[str]]] = {}
    targets: dict[str, tuple[str, int] | None] = {}
    for path in sorted(root.glob("*.go")):
        if path.name.startswith((".", "_")) or path.name.endswith("_test.go"):
            continue
        if path.is_symlink() or not path.is_file():
            return {}
        source = path.read_bytes()
        tree = parser.parse(source)
        nodes = QueryCursor(query).captures(tree.root_node)
        conditional = build_constrained(path, source) or any(
            n.text in (b'"C"', b"`C`") or b"\\" in (n.text or b"") for n in nodes.get("import", [])
        )
        if not conditional:
            if tree.root_node.has_error or len(nodes.get("package", [])) != 1:
                return {}
            packages.add(nodes["package"][0].text)
            sources[path] = source, {(n.text or b"").decode() for n in nodes.get("call", [])}
        for node in nodes.get("other", []):
            targets[(node.text or b"").decode()] = None
        for node in nodes.get("function", []):
            name = (node.text or b"").decode()
            if conditional or name in targets or name in {"_", "init"}:
                targets[name] = None
            else:
                targets[name] = path.name, node.start_byte

    if len(packages) != 1 or b"_" in packages:
        return {}
    edges: dict[Site, Edge] = {}
    for path, (source, calls) in sources.items():
        remote = {
            name: target
            for name in calls
            if (target := targets.get(name)) and target[0] != path.name
        }
        if not remote:
            continue
        # Appending stubs exercises the production shadow and closure checks at original offsets.
        stubs = "".join(f"\nfunc {name}() {{}}\n" for name in sorted(remote)).encode()
        parsed = parse_source(path, "go", source + stubs)
        for ref in parsed.references:
            if ref.local_target_id and ref.from_symbol and ref.name in remote:
                site = Site(path.name, ref.start_line, ref.start_byte_col)
                edges[site] = (ref.name, ref.from_symbol.start_byte, *remote[ref.name])
    return edges


def audit(root: Path, dump: Path) -> Counter[str]:
    """Compare every prediction and every compiler cross-file site in both directions."""
    return compare(candidates(root), dump)


def compare(predicted: dict[Site, Edge], dump: Path) -> Counter[str]:
    expected: dict[Site, Edge] = {}
    counts: Counter[str] = Counter()
    for row in dump.read_text().splitlines():
        file, line, col, name, kind, target, _, owner, offset = row.split("\t")
        if kind == "local-function" and file != target:
            site = Site(file, int(line), int(col))
            if site in expected:
                raise ValueError(f"Duplicate compiler site {site}")
            expected[site] = (name, int(owner), target, int(offset))
            if owner == "-1":
                counts["no_named_caller"] += 1
        else:
            counts["other_bare"] += 1
    if not expected and not counts:
        raise ValueError("No compiler sites. Check the dump and root.")
    counts["expected"] = len(expected)
    counts["predicted"] = len(predicted)
    counts["matched"] = sum(expected.get(site) == edge for site, edge in predicted.items())
    return counts


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("dump", type=Path)
    args = cli.parse_args()
    print(audit(args.root, args.dump))
