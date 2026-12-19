"""Audit Rust invocation edges against rustc 1.92 HIR declarations and typed calls."""

import argparse
import json
import os
import re
import sqlite3
import subprocess
import tomllib
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from synapse.core.indexing import index_workspace
from synapse.core.workspace import db_path

type Site = tuple[str, int, int]
_SPAN = re.compile(r"(.+?\.rs):(\d+):(\d+): (\d+):(\d+) \(#0\),")
_OWNER = re.compile(r"DefId\((0:\d+ ~ .+)\) => OwnerNodes \{")
_HEADER = re.compile(r"DefId\((0:\d+ ~ .+)\):$")
_PATH = re.compile(r"(?:::)?(?:(?:r#)?\w+::)*((?:r#)?\w+)(?=\s*(?:\(|::<))")
_PREFIX = re.compile(rb"(?://[^\n]*\n|#\[[^\n]*?\])\s*")


@dataclass(frozen=True, slots=True)
class Declaration:
    path: str
    offset: int
    end: int
    name: str
    kind: str


@dataclass(frozen=True, slots=True)
class Call:
    caller: Declaration | None
    target: Declaration | None
    binding: str


@dataclass(slots=True)
class Manifest:
    sources: dict[str, bytes]
    calls: dict[Site, Call]
    excluded: Counter[str]


def position(lines: list[bytes], span: re.Match[str], start: int = 2) -> tuple[int, int, str]:
    line, column = int(span[start]), int(span[start + 1]) - 1
    text = lines[line - 1].decode("utf-8-sig" if line == 1 else "utf-8")
    byte = len(text[:column].encode()) + 1
    if line == 1 and lines[0].startswith(b"\xef\xbb\xbf"):
        byte += 3
    return line, byte, text[column:]


def declarations(hir: Path, lines: dict[str, list[bytes]]) -> dict[str, Declaration]:
    result: dict[str, Declaration] = {}
    # Match the outer item span. FnSig omits the function body.
    key = kind = ""
    with hir.open() as stream:
        for record in stream:
            if owner := _OWNER.match(record):
                key, kind = owner[1], ""
            elif record == "                kind: Fn {\n":
                kind = "function"
            elif record == "                kind: Fn(\n":
                kind = "method"
            elif kind and record.startswith("                span: "):
                span = _SPAN.fullmatch(record.strip()[6:])
                if span and span[1] in lines:
                    source = lines[span[1]]
                    line, byte, _ = position(source, span)
                    last, col, _ = position(source, span, 4)
                    offset = sum(map(len, source[: line - 1])) + byte - 1
                    end = sum(map(len, source[: last - 1])) + col - 1
                    name = key.rpartition("::")[2]
                    result[key] = Declaration(span[1], offset, end, name, kind)
                kind = ""
    if not result:
        raise ValueError("No HIR source declarations")
    return result


def typed_calls(thir: Path) -> Iterator[tuple[str, str, str]]:
    """One typed call per THIR Call expression, including generated calls."""
    owner = ""
    with thir.open() as stream:
        for line in stream:
            if match := _HEADER.match(line):
                owner = match[1]
            elif line.strip() == "kind: Call {":
                ty = next(stream).strip()
                callee = ""
                if ty == "ty: FnDef(":
                    target = re.fullmatch(r"DefId\((\d+:\d+ ~ .+)\),", next(stream).strip())
                    if not target:
                        raise ValueError("Unknown THIR target format")
                    callee = target[1]
                flag = next(line.strip() for line in stream if "from_hir_call:" in line)
                span = next(stream).strip()
                if not owner or not span.startswith("fn_span: "):
                    raise ValueError("Unknown THIR call format")
                yield owner, callee, span[9:] if flag == "from_hir_call: true," else ""


def extract(
    sources: dict[str, bytes], hir: Path, thir: Path, *, ambiguous: set[Site] | None = None
) -> Manifest:
    lines = {k: v.splitlines(keepends=True) for k, v in sources.items()}
    decls = declarations(hir, lines)
    manifest = Manifest(sources, {}, Counter())
    for owner, callee, raw in typed_calls(thir):
        if not raw:
            manifest.excluded["lowering"] += 1
            continue
        span = _SPAN.fullmatch(raw)
        if not span or span[1] not in lines:
            manifest.excluded["non-source"] += 1
            continue
        line, byte, text = position(lines[span[1]], span)
        if not (path := _PATH.match(text)):
            manifest.excluded["unkeyed"] += 1
            continue
        key = span[1], line, byte + len(text[: path.start(1)].encode())
        if key in manifest.calls or (ambiguous is not None and key in ambiguous):
            if ambiguous is None:
                raise ValueError(f"Duplicate compiler site at {key}")
            # Several macro expansions can share one physical site.
            ambiguous.add(key)
            manifest.calls.pop(key, None)
            continue
        target = decls.get(callee)
        if target:
            binding = target.kind
        elif not callee:
            binding = "indirect"
        elif callee.startswith("0:"):
            binding = "other-local"
        else:
            binding = "external"
        manifest.calls[key] = Call(decls.get(owner), target, binding)
    return manifest


def check(root: Path, features: list[str]) -> Manifest:
    package = tomllib.loads((root / "Cargo.toml").read_text())["package"]
    command = [
        "rustc",
        "--crate-type=lib",
        "--edition",
        package.get("edition", "2015"),
        "--crate-name",
        package["name"].replace("-", "_"),
        "src/lib.rs",
    ]
    for feature in features:
        command.extend(["--cfg", f'feature="{feature}"'])
    with TemporaryDirectory() as work:
        tmp = Path(work)
        subprocess.run(
            [*command, "--emit=metadata,dep-info", "--out-dir", tmp], cwd=root, check=True
        )
        deps = next(tmp.glob("*.d")).read_text().splitlines()[0].split(": ", 1)[1].split()
        sources = {f: (root / f).read_bytes() for f in deps if f.endswith(".rs")}
        for mode in ("hir-tree", "thir-flat"):
            with (tmp / mode).open("wb") as dump:
                subprocess.run(
                    [*command, f"-Zunpretty={mode}"],
                    cwd=root,
                    stdout=dump,
                    env=dict(os.environ, RUSTC_BOOTSTRAP="1"),
                    check=True,
                )
        return extract(sources, tmp / "hir-tree", tmp / "thir-flat")


def predictions(root: Path, manifest: Manifest) -> dict[Site, sqlite3.Row]:
    stats = index_workspace(root, force=True)
    if stats.failed_files or "rust" not in stats.languages:
        raise ValueError(stats)
    result: dict[Site, sqlite3.Row] = {}
    with closing(sqlite3.connect(db_path(root))) as db:
        db.row_factory = sqlite3.Row
        for row in db.execute("""
            SELECT r.from_file_path, r.start_line, r.start_byte_col,
                   r.resolution, r.usage_kind,
                   c.file_path AS c_path, c.start_byte AS c_offset, c.end_byte AS c_end,
                   c.name AS c_name, c.kind AS c_kind,
                   t.file_path AS t_path, t.start_byte AS t_offset, t.end_byte AS t_end,
                   t.name AS t_name, t.kind AS t_kind
            FROM relations r
            LEFT JOIN symbols c ON c.id = r.from_symbol_id
            LEFT JOIN symbols t ON t.id = r.to_symbol_id
            WHERE r.kind = 'references'
            """):
            if row[0] not in manifest.sources:
                continue
            key = row[0], row[1], row[2]
            if key in result:
                raise ValueError(f"Duplicate reference at {key}")
            result[key] = row
    return result


def trusted(row: sqlite3.Row) -> bool:
    return row["resolution"] in {"exact", "scoped"} and row["usage_kind"] == "invocation"


def endpoint(expected: Declaration | None, row: sqlite3.Row, prefix: str, data: Manifest) -> str:
    if expected is None or any(
        row[prefix + field] != getattr(expected, field) for field in ("path", "name", "kind", "end")
    ):
        return "miss"
    offset = row[prefix + "offset"]
    return check_start(expected, offset, data.sources[expected.path])


def check_start(expected: Declaration, offset: int, source: bytes) -> str:
    if offset == expected.offset:
        return "hit"
    if offset < expected.offset:
        gap = source[offset : expected.offset]
        if re.fullmatch(rb"(?:" + _PREFIX.pattern + rb")+", gap):
            return "prefix"
    return "miss"


def compare(data: Manifest, rows: dict[Site, sqlite3.Row]) -> Iterator[dict[str, Any]]:
    for key, call in data.calls.items():
        row = rows.get(key)
        if not call.caller:
            scope = "no-owner"
        elif not call.target:
            scope = "control" if call.binding != "other-local" else "other-local"
        else:
            scope = "same" if call.target.path == key[0] else "cross"
        status = "missing"
        c = t = None
        if row:
            status = row["resolution"]
            if trusted(row) or status == "unique-name":
                c = endpoint(call.caller, row, "c_", data)
                t = endpoint(call.target, row, "t_", data)
                score = "miss" if "miss" in (c, t) else "prefix" if "prefix" in (c, t) else "hit"
                status = ("trusted" if trusted(row) else "hint") + "-" + score
        yield {
            "site": key,
            "scope": scope,
            "status": status,
            "caller_check": c,
            "target_check": t,
            **asdict(call),
            "row": dict(row) if row else None,
        }
    for key, row in rows.items():
        if key not in data.calls and trusted(row):
            yield {"site": key, "scope": "extra", "status": "extra", "row": dict(row)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--features", nargs="*", default=[])
    parser.add_argument("--sites", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    data = check(root, args.features)
    counts: Counter[str] = Counter()
    for item in compare(data, predictions(root, data)):
        counts[f"{item['scope']}/{item['status']}"] += 1
        if args.sites:
            print(json.dumps(item, sort_keys=True))
    if not args.sites:
        print(
            json.dumps(
                dict(files=len(data.sources), excluded=data.excluded, counts=counts), sort_keys=True
            )
        )


if __name__ == "__main__":
    main()
