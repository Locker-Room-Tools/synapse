"""Join trusted Rust calls to rustc 1.92 HIR owners and resolved paths."""

import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from synapse.core.workspace import db_path

_OUTER = re.compile(rb"(?://[^\n]*\n|#\[inline(?:\((?:always|never)\))?\])\s*")
_OWNER = re.compile(r"DefId\(0:(\d+) ~ .*\) => OwnerNodes \{")
_SPAN = r"span: (.+?\.rs):(\d+):(\d+): \d+:\d+ \(#0\),"
_SIG = re.compile(r"lifetime_elision_allowed: (?:true|false),\n},\n" + _SPAN)
_PATH = re.compile(
    r"kind: Call\(\nExpr \{\nhir_id: [^\n]+\nkind: Path\(\nResolved\(\nNone,\nPath \{\n"
    + _SPAN
    + r"\nres: (?:Def\(\n(\w+),\nDefId\((\d+:\d+) ~ |(Local|SelfCtor)\()"
)


@dataclass(frozen=True, slots=True)
class Site:
    file: str
    line: int
    column: int


def owners(dump: Path) -> Iterator[tuple[str, str]]:
    """Read one owner at a time. Whitespace-stripped dumps are also accepted."""
    key = ""
    lines: list[str] = []
    with dump.open(encoding="utf-8") as stream:
        for line in stream:
            if match := _OWNER.match(line):
                if key:
                    yield key, "".join(lines)
                key = "0:" + match[1]
                lines.clear()
            lines.append(line.lstrip())
    if key:
        yield key, "".join(lines)


def audit(root: Path, dump: Path) -> Counter[str]:
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            "SELECT r.from_file_path,r.start_line,r.start_byte_col,"
            "a.file_path,a.start_byte,b.file_path,b.start_byte FROM relations r "
            "JOIN symbols a ON a.id=r.from_symbol_id JOIN symbols b ON b.id=r.to_symbol_id "
            "WHERE r.kind='references' AND r.usage_kind='invocation' "
            "AND r.resolution IN ('scoped','exact')"
        ).fetchall()
        digests = dict(db.execute("SELECT path, content_hash FROM files"))

    contents = {
        name: (root / name).read_bytes() for row in rows for name in (row[0], row[3], row[5])
    }
    for name, data in contents.items():
        if hashlib.sha256(data).hexdigest() != digests[name]:
            raise ValueError(f"Stale index for {name}")
    lines = {name: data.split(b"\n") for name, data in contents.items()}

    def declaration(file: str, offset: int) -> Site:
        data = contents[file]
        # FnSig begins after line comments and compiler hints. Never skip arbitrary lines.
        while prefix := _OUTER.match(data, offset):
            offset = prefix.end()
        return Site(file, data.count(b"\n", 0, offset) + 1, offset - data.rfind(b"\n", 0, offset))

    def location(match: re.Match[str]) -> Site | None:
        # The input directory is named after the pinned Cargo package.
        _, sep, file = match[1].rpartition(f"/{root.name}/src/")
        if not sep or file not in lines:
            return None
        line, col = int(match[2]), int(match[3])
        prefix = lines[file][line - 1].decode("utf-8")[: col - 1]
        return Site(file, line, len(prefix.encode("utf-8")) + 1)

    definitions: dict[str, Site] = {}
    calls: dict[Site, set[tuple[str, str, str]]] = defaultdict(set)
    for owner, body in owners(dump):
        if (signature := _SIG.search(body)) and (site := location(signature)):
            definitions[owner] = site
        for match in _PATH.finditer(body):
            if site := location(match):
                calls[site].add((owner, match[4] or match[6], match[5] or ""))

    counts: Counter[str] = Counter()
    for path, line, col, source, start, target, dest in rows:
        key = Site(path, line, col)
        if not (paths := calls.get(key)):
            counts["unjoined"] += 1
            continue
        if len(paths) != 1:
            counts["multiple"] += 1
            continue
        caller, kind, callee = next(iter(paths))
        if kind != "Fn" or not callee.startswith("0:"):
            counts["wrong_kind_or_crate"] += 1
        elif caller not in definitions or callee not in definitions:
            counts["missing_owner"] += 1
        elif definitions[callee] != declaration(target, dest):
            counts["wrong_target"] += 1
        elif definitions[caller] != declaration(source, start):
            counts["wrong_caller"] += 1
        else:
            counts["match"] += 1
    if not counts["match"]:
        raise ValueError("No matching Rust calls. Check the compiler format and source root.")
    return counts


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("dump", type=Path)
    args = cli.parse_args()
    result = audit(args.root.resolve(), args.dump)
    print(args.root.name, json.dumps(result, sort_keys=True))
    if any(key.startswith("wrong_") for key in result):
        raise SystemExit(1)
