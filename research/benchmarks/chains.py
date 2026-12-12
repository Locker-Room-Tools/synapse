"""Replay two-hop evidence questions with source labels independent of the index."""

import argparse
import json
import sqlite3
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from typing import Any

from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_path


@dataclass(frozen=True, slots=True)
class Chain:
    start_file: str
    start: str
    first: int
    via_file: str
    via: str
    second: int
    end_file: str
    end: str

    def prompt(self) -> str:
        return (
            f"Trace a two-call route from {self.start} in {self.start_file} to "
            f"{self.end} in {self.end_file}. Give the intermediate function, "
            "both call locations and their resolution. Flag missing evidence."
        )

    def check_source(self, root: Path) -> None:
        for path, line, name in (
            (self.start_file, self.first, self.via),
            (self.via_file, self.second, self.end),
        ):
            if (
                line < 1
                or name not in (root / path).read_text(encoding="utf-8").splitlines()[line - 1]
            ):
                raise ValueError(f"Stale label at {path}:{line}")
        if self.end not in (root / self.end_file).read_text(encoding="utf-8"):
            raise ValueError(f"Stale endpoint in {self.end_file}")


def questions(language: str) -> list[Chain]:
    cases = []
    for row in Path(__file__).with_name(language + ".paths").read_text().splitlines():
        a, start, x, b, via, y, c, end = row.split()
        cases.append(Chain(a, start, int(x), b, via, int(y), c, end))
    return cases


def score_path(case: Chain, data: dict[str, Any]) -> str:
    if data["status"] != "found":
        return data["status"] if isinstance(data["status"], str) else "invalid"
    nodes = [(n["file"], n["n"]) for n in data["nodes"]]
    sites = [
        (s["file"], s["line"])
        for s in data["hops"]
        if s["res"] in ("exact", "scoped") and s["use"] == "invocation"
    ]
    if nodes == [
        (case.start_file, case.start),
        (case.via_file, case.via),
        (case.end_file, case.end),
    ] and sites == [(case.start_file, case.first), (case.via_file, case.second)]:
        return "verified"
    return "review"


def score_batch(case: Chain, data: dict[str, Any]) -> str:
    by_name = {s["n"]: s for s in data.get("symbols", [])}
    files = data.get("files", [])
    evidence: list[dict[str, bool]] = []
    for name, key, file, line in (
        (case.start, "callees", case.start_file, case.first),
        (case.end, "callers", case.via_file, case.second),
    ):
        seen: dict[str, bool] = {}
        for h, n, f, _, sites, *_rest in by_name.get(name, {}).get(key, []):
            if not h or n != case.via or f is None or files[f] != case.via_file:
                continue
            for site, at, res, _, use in sites:
                if files[site] == file and at == line and use == "invocation":
                    seen[h] = seen.get(h, False) or res in ("exact", "scoped")
        evidence.append(seen)
    left, right = evidence
    shared = left.keys() & right.keys()
    if any(left[h] and right[h] for h in shared):
        return "verified"
    return "weak" if shared else "missing"


def replay(
    root: Path, index: SymbolIndex, cases: list[Chain], count: Callable[[str], int]
) -> dict[str, dict[str, int]]:
    totals: dict[str, Counter[str]] = {"path": Counter(), "batch": Counter()}
    for case in cases:
        case.check_source(root)
        terms = (case.start, case.end)
        start = perf_counter_ns()
        raw = orient_workspace(index, OrientRequest(terms), workspace_root=root)
        orient_ns = perf_counter_ns() - start
        data = json.loads(raw)
        hits = {
            (s["n"], data["files"][s["f"]]): s["h"]
            for k in ("matches", "weak")
            for s in data.get(k, [])
            if s.get("k") == "function"
        }
        keys = ((case.start, case.start_file), (case.end, case.end_file))
        orientation = count(json.dumps({"terms": terms}, separators=(",", ":"))) + count(raw)
        for arm, results in totals.items():
            results.update(tokens=orientation, requests=1, ns=orient_ns)
            if not all(key in hits for key in keys):
                results["orientation_miss"] += 1
                continue
            symbols = tuple(hits[k] for k in keys)
            args: dict[str, object] = {"symbols": symbols}
            if arm == "path":
                args["mode"] = "path"
            request = InspectRequest(symbols, mode="path" if arm == "path" else "default")
            start = perf_counter_ns()
            response = inspect_symbols(index, request, workspace_root=root)
            elapsed = perf_counter_ns() - start
            score = score_path if arm == "path" else score_batch
            results[score(case, json.loads(response))] += 1
            results.update(
                tokens=count(json.dumps(args, separators=(",", ":"))) + count(response),
                requests=1,
                ns=elapsed,
            )
    return dict(totals)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=("py", "ts"))
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--prompts", action="store_true")
    args = parser.parse_args()
    cases = questions(args.language)
    if args.prompts:
        for case in cases:
            print(case.prompt())
        return
    root = args.workspace.resolve(strict=True)
    codec = import_module("tiktoken").get_encoding("o200k_base")
    with TemporaryDirectory() as temp:
        path = Path(temp) / "index.db"
        with (
            closing(sqlite3.connect(db_path(root).as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(path)) as dst,
        ):
            src.backup(dst)
        print(
            json.dumps(
                replay(root, SymbolIndex(path), cases, lambda s: len(codec.encode_ordinary(s)))
            )
        )


if __name__ == "__main__":
    main()
