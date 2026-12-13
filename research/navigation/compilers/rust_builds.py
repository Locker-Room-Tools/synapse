"""Compare Rust unique-name hints with active files and imports in a single build."""

import argparse
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from research.navigation.compilers.cross_file import rust_sites
from research.navigation.compilers.rust_calls import _SIG, _SPAN, Site, owners
from research.navigation.compilers.rust_guards import unique_hint
from synapse.core.workspace import db_path

# Use owners contain the resolved destination even for re-exports. Do not
# inspect expression resolutions here. They are the labels in rust_sites.
_USE = re.compile(
    r"DefId\(0:\d+ ~ ([^\n]+)::\{use#\d+}\) => OwnerNodes \{\n"
    r".*?\nkind: Use\(\nPath \{\n" + _SPAN + r"\nres: PerNS \{\n(?:value_ns: None,\n)?"
    r"(?:value|type)_ns: Some\(\nDef\(\n(Fn|Mod),\nDefId\((0:\d+) ~ ([^\n]+)\),\n"
    r".*?\nSingle\(\n(\w+)#0,",
    re.DOTALL,
)
type Location = tuple[str, int]


def imports(root: Path, dump: Path) -> dict[tuple[str, str], Location]:
    """Flatten explicit local uses by file, including one imported module prefix."""
    prefix = f"/{root.name}/src/"
    definitions: dict[str, Location] = {}
    functions: dict[str, dict[str, str]] = defaultdict(dict)
    bindings: dict[tuple[str, str], set[str]] = defaultdict(set)
    modules: list[tuple[str, str, str]] = []
    for owner, body in owners(dump):
        if (sig := _SIG.search(body)) and prefix in sig[1]:
            definitions[owner] = sig[1].rpartition(prefix)[2], int(sig[2])
        if not (use := _USE.match(body)) or prefix not in use[2]:
            continue
        scope, source, _, _, kind, target, resolved, name = use.groups()
        file = source.rpartition(prefix)[2]
        if kind == "Fn":
            bindings[file, name].add(target)
            functions[scope][name] = target
        else:
            modules.append((file, name, resolved))
    for file, module, resolved in modules:
        for name, target in functions.get(resolved, {}).items():
            bindings[file, f"{module}::{name}"].add(target)
    return {
        key: definitions[target]
        for key, targets in bindings.items()
        if len(targets) == 1 and (target := next(iter(targets))) in definitions
    }


def spelling(root: Path, site: Site) -> str:
    line = (root / site.file).read_bytes().split(b"\n")[site.line - 1]
    offset = site.column - 1
    prefix = re.search(rb"(?:\w+::)*$", line[:offset])
    leaf = re.match(rb"\w+", line[offset:])
    if prefix is None or leaf is None:
        return ""
    return (prefix[0] + leaf[0]).decode()


def audit(root: Path, dump: Path, dep_info: Path) -> Counter[str]:
    """Bucket hints by file membership, import agreement and HIR call label."""
    prefix = f"/{root.name}/src/"
    files = {
        row.rpartition(prefix)[2][:-1]
        for row in dep_info.read_text().splitlines()
        if row.endswith(".rs:") and prefix in row
    }
    if "lib.rs" not in files:
        raise ValueError("Expected an absolute lib.rs dependency for the indexed crate.")
    uses = imports(root, dump)
    results: Counter[str] = Counter()
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        for site, path, line in rust_sites(root, dump):
            if site.file not in files or path not in files:
                raise ValueError("Compiler site outside build dependencies. Check the build pair.")
            if (hint := unique_hint(db, site)) is None:
                results["other"] += 1
                continue
            active = "listed" if hint.file in files else "absent"
            binding = uses.get((site.file, spelling(root, site)))
            status = "unknown"
            if binding:
                status = "agree" if hint.matches(*binding) else "conflict"
            verdict = "hit" if hint.matches(path, line) else "miss"
            results[f"{active}_{status}_{verdict}"] += 1
    if not results:
        raise ValueError("No cross-file compiler sites. Check the dump and root.")
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("dump", type=Path)
    cli.add_argument("dep_info", type=Path)
    args = cli.parse_args()
    print(audit(args.root.resolve(), args.dump, args.dep_info))
