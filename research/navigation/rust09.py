"""Re-score the frozen filtered SCIP proposals against independent Cargo builds."""

import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from typing import Any

from tree_sitter import Parser, Tree

from research.engine.rust50 import Declaration, Site, check_start
from synapse.core.languages import get_installed_language
from synapse.core.workspace import db_path

type Row = dict[str, Any]
type Facts = dict[Site, tuple[sqlite3.Row, sqlite3.Row]]


@lru_cache(maxsize=32)
def source_tree(data: bytes) -> Tree:
    return Parser(get_installed_language("rust")).parse(data)


def owner(data: bytes, line: int, column: int) -> str:
    point = line - 1, column - 1
    node = source_tree(data).root_node.named_descendant_for_point_range(point, point)
    while node:
        if node.type in {
            "function_item",
            "closure_expression",
            "const_item",
            "static_item",
            "async_block",
            "const_block",
        }:
            return node.type
        node = node.parent
    return "unknown"


def functions(root: Path, facts: Facts) -> Facts:
    sources = {path: (root / path).read_bytes() for path in {key[0] for key in facts}}
    return {k: pair for k, pair in facts.items() if owner(sources[k[0]], *k[1:]) == "function_item"}


def proposals(root: Path, targets: Path, selected: set[Site]) -> Facts:
    """Rebind each frozen position to one caller and one indexed fn in the same source."""
    mapping = {tuple(key): value for key, value in json.loads(targets.read_text())}
    sources = {p.relative_to(root).as_posix(): p.read_bytes() for p in (root / "src").rglob("*.rs")}
    starts = {f: [0, *(m.end() for m in re.finditer(rb"\n", raw))] for f, raw in sources.items()}
    result: Facts = {}
    with closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        items: dict[str, list[sqlite3.Row]] = defaultdict(list)
        for row in db.execute("SELECT * FROM symbols WHERE kind IN ('function','method')"):
            items[row["file_path"]].append(row)
        for key in sorted(selected):
            ((_, ((file, line, col),)),) = mapping[key]
            pos = starts[file][line - 1] + col - 1
            buf = sources[file]
            (target,) = (
                s
                for s in items[file]
                if s["start_byte"] <= pos < s["end_byte"]
                and buf.startswith(s["name"].encode(), pos)
                and re.search(rb"\bfn\s+(?:r#)?$", buf[s["start_byte"] : pos])
            )
            (caller,) = db.execute(
                """SELECT s.*, r.id AS rid, r.to_symbol_id, r.resolution, r.usage_kind
                   FROM relations r JOIN symbols s ON s.id=r.from_symbol_id
                   WHERE r.kind='references' AND r.from_file_path=? AND r.start_line=?
                   AND r.start_byte_col=?""",
                key,
            )
            result[key] = caller, target
    return result


def same(row: sqlite3.Row, decl: Row | None, sources: dict[str, bytes]) -> bool:
    if not decl:
        return False
    expected = Declaration(**decl)
    return (row["file_path"], row["end_byte"], row["name"], row["kind"]) == (
        expected.path,
        expected.end,
        expected.name.removesuffix("#1"),
        expected.kind,
    ) and check_start(expected, row["start_byte"], sources[expected.path]) != "miss"


def classify(root: Path, facts: Facts, labels: Path) -> Iterator[Row]:
    data = json.loads(labels.read_text())
    defs = defaultdict(list)
    for d in data["declarations"]:
        defs[d["path"], d["end"]].append(d)
    calls = {tuple(key): call for key, call in data["calls"]}
    ambiguous = {tuple(key) for key in data.get("ambiguous", [])}
    sources = {p.relative_to(root).as_posix(): p.read_bytes() for p in (root / "src").rglob("*.rs")}

    def active(row: sqlite3.Row) -> bool:
        candidates = defs[row["file_path"], row["end_byte"]]
        return sum(same(row, decl, sources) for decl in candidates) == 1

    for key, (caller, target) in facts.items():
        call = calls.get(key)
        # rust50 keys Type::<T>::new at Type. Locate the same-line new token.
        path, line, col = key
        generic = False
        if not call and key not in ambiguous and target["name"] == "new":
            prefix = sources[path].splitlines()[line - 1][: col - 1]
            if match := re.search(rb"\b\w+::<(?:[^<>]|<[^<>]+>)+>::$", prefix):
                call = calls.get((path, line, match.start() + 1))
                generic = call is not None
        if key in ambiguous:
            status = "ambiguous"
        elif not call:
            status = "no-site"
        elif not call["caller"]:
            status = "no-owner"
        elif not same(caller, call["caller"], sources):
            status = "caller-conflict"
        elif not same(target, call["target"], sources):
            status = "target-conflict"
        else:
            status = "match"
        yield dict(
            site=key,
            status=status,
            generic=generic,
            caller=active(caller),
            target=active(target),
            target_match=bool(call and same(target, call["target"], sources)),
        )


def corpus(base: Path) -> Iterator[tuple[str, Path, Facts, dict[Site, str]]]:
    for group in ("scip", "hold"):
        folder = base / group
        grouped: dict[str, dict[Site, str]] = defaultdict(dict)
        for name, (path, line, col), scope in json.loads((folder / "open.json").read_text()):
            grouped[name][path, line, col] = scope
        for name, sites in sorted(grouped.items()):
            (root,) = (base / "crates").glob(name + "-[0-9]*")
            facts = proposals(root, folder / f"{name}.targets", set(sites))
            yield name, root, facts, sites


def audit(base: Path) -> None:
    gap: Counter[str] = Counter()
    real: Counter[str] = Counter()
    with (base / "audit.jsonl").open("w") as out:
        for name, root, facts, sites in corpus(base):
            builds = {}
            for file in sorted((base / "labels").glob(f"{name}.*.json")):
                builds[file.stem.split(".", 1)[1]] = {
                    r.pop("site"): r for r in classify(root, facts, file)
                }
            default = base / "labels" / f"{name}.lib.default.json"
            export = base / "full" / f"{name}.targets"
            full = proposals(root, export, set(sites))
            real.update(r["status"] for r in classify(root, full, default))
            if name == "bytes":
                controls = {
                    ("src/bytes.rs", 1002, 24),
                    ("src/bytes.rs", 1197, 19),
                    ("src/bytes.rs", 1274, 19),
                }
                assert controls.isdisjoint(sites)
                for path in (export, base / "batch" / "bytes.targets"):
                    raw = proposals(root, path, controls)
                    assert all(
                        r["status"] == "target-conflict" for r in classify(root, raw, default)
                    )
            for key, scope in sites.items():
                results = {build: rows[key] for build, rows in builds.items()}
                kind = owner((root / key[0]).read_bytes(), *key[1:])
                if scope in ("no-owner", "unlabelled"):
                    first = next((b for b, r in results.items() if r["status"] == "match"), None)
                    if first:
                        gap[first] += 1
                    elif any(
                        r["target_match"] and r["status"] == "no-owner" for r in results.values()
                    ):
                        gap[kind] += 1
                    else:
                        gap["unresolved"] += 1
                print(
                    json.dumps(dict(crate=name, site=key, scope=scope, owner=kind, builds=results)),
                    file=out,
                )
    print("Previously unscored", gap)
    print("Published manifest, default library", real)


if __name__ == "__main__":
    audit(Path(sys.argv[1]).resolve())
