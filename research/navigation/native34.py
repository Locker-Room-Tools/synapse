"""Replay fixed direct-call labels against the installed cycle 33 wheel."""

import asyncio
import json
import os
import shutil
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.semantics import bind
from synapse.core.watch import project_workspace, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path


@dataclass(frozen=True)
class Case:
    language: str
    kind: str
    caller: str
    target: str
    sites: str

    def file(self, anchor: str) -> str:
        prefix = {"typescript": "src/", "python": "idna/"}.get(self.language, "")
        return prefix + anchor.split(":")[0]


def labels() -> list[Case]:
    lines = Path(__file__).with_name("coverage34.tsv").read_text().splitlines()
    return [Case(*line.split("\t")) for line in lines[1:]]


def validate(root: Path, case: Case) -> None:
    for anchor in (case.caller, case.target):
        _, line, name = anchor.split(":")
        lines = (root / case.file(anchor)).read_bytes().splitlines()
        assert name.encode() in lines[int(line) - 1], anchor
    if case.sites != "-":
        lines = (root / case.file(case.caller)).read_bytes().splitlines()
        target = case.target.split(":")[2].encode()
        for site in case.sites.split():
            row, column = map(int, site.split(":"))
            assert lines[row - 1][column - 1 :].startswith(target), (case, site)


def score(case: Case, keys: list[str], page: dict[str, Any], verified: bool) -> str:
    if page["status"] == "not-found":
        return "miss"
    assert page["status"] == "found", page
    nodes = [node["h"] for node in page["nodes"]]
    assert [nodes[0], nodes[-1]] == keys and len(nodes) == len(page["hops"]) + 1
    if len(nodes) > 2:
        return "indirect"
    hop = page["hops"][0]
    line = str(hop["line"])
    sites = case.sites.split()
    if verified:
        assert hop["res"] == "backend"
        if case.kind == "constructor":
            assert hop["use"] == "object-creation"
        ok = f"{line}:{hop['column']}" in sites
    else:
        ok = line in {site.split(":")[0] for site in sites}
    if not ok or hop["file"] != case.file(case.caller):
        return "wrong"
    return "hit"


async def paths(
    python: Path,
    root: Path,
    cases: list[Case],
    verified: bool,
    ids: dict[str, str],
    *,
    grant: bool = False,
    entry: Path | None = None,
) -> list[str]:
    from research.navigation.native24 import call, orient_handles
    from research.navigation.native26 import session

    status: Counter[str] = Counter()
    seen: set[str] = set()
    generations = set()
    results = []
    async with session(
        python, root, root if verified or grant else None, verified, entry=entry
    ) as client:
        for anchor in dict.fromkeys(a for c in cases for a in (c.caller, c.target)):
            file = cases[0].file(anchor)
            _, line, name = anchor.split(":")
            page = json.loads(await call(client, None, terms=[name], path_scope=file))
            page["matches"] = page.get("matches", []) + page.get("weak", [])
            handles = orient_handles(json.dumps(page))
            with SymbolIndex(db_path(root), read_only=True).read_session() as reads:
                matches = [
                    s
                    for s in reads.list_symbols_for_file(file)
                    if s.name == name and s.start_line <= int(line) <= s.end_line
                ]
            # A constructor and its enclosing type can share the same name.
            matches = [s for s in matches if s.start_line == int(line)] or matches
            if len(matches) != 1:
                print("index gap", anchor, len(matches))
                continue
            symbol = matches[0]
            key = symbol_handle(symbol.id)
            assert ids.setdefault(anchor, key) == key
            if handles.get((name, file, symbol.start_line)) == key:
                seen.add(anchor)
            else:
                print("orient gap", anchor)
        for c in cases:
            if c.caller not in seen or c.target not in seen:
                results.append("index" if c.caller not in ids or c.target not in ids else "orient")
                continue
            keys = [ids[c.caller], ids[c.target]]
            assert keys[0] != keys[1]
            async with asyncio.timeout(90):
                while True:
                    page = json.loads(await call(client, None, symbols=keys, mode="path"))
                    coverage = page["coverage"]
                    assert coverage["scope"] == (
                        "verified-backend-calls" if verified else "indexed-exact-scoped-calls"
                    ), page
                    if page["status"] not in ("unavailable", "stale"):
                        break
                    assert verified and not {"hops", "nodes", "src"}.intersection(page)
                    status[page["status"]] += 1
                    await asyncio.sleep(0.1)
            if verified:
                generations.add(coverage["generation"])
            result = score(c, keys, page, verified)
            if coverage["limits_hit"]:
                print("limit", c.caller, c.target, result, coverage["limits_hit"])
            status.update(coverage["limits_hit"])
            results.append(result)
    assert len(generations) == int(verified)
    print(root.name, verified, len(seen), dict(status), dict(Counter(results)))
    return results


def evidence(root: Path, cases: list[Case], ids: dict[str, str]) -> list[str]:
    with patch.dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root)):
        host = project_workspace(root)
    assert host
    deadline = time.monotonic() + 90
    with host.watch(events=False):
        while (batch := host.calls()) is None:
            assert not host.error and time.monotonic() < deadline, host.error
            time.sleep(0.1)
        assert host.current() == batch.snapshot
    sites = {}
    counts: Counter[str] = Counter()
    with SymbolIndex(db_path(root), read_only=True).read_session() as reads:
        for _, fact in batch.outgoing:
            bound = bind(reads, fact, batch.snapshot)
            gap: str = "bound" if bound.call_site else bound.gap or "unindexed-site"
            counts[gap] += 1
            file, offset = fact.site.file, fact.site.start
            data = (root / file).read_bytes()
            line = data.count(b"\n", 0, offset) + 1
            col = offset - data.rfind(b"\n", 0, offset)
            if gap != "bound":
                print("rejected", gap, file, line, col, fact.targets[0].file)
            sites[file, f"{line}:{col}"] = gap, bound.owner_handle, bound.handle
    print(root.name, "batch", len(batch.outgoing), dict(counts), dict(batch.excluded))
    bound_sites: Counter[str] = Counter()
    results = []
    for c in cases:
        if c.sites == "-":
            results.append("-")
            continue
        outcomes = set()
        for site in c.sites.split():
            record = sites.get((c.file(c.caller), site))
            if record:
                gap, owner, target = record
                if gap == "bound" and (owner, target) != (ids.get(c.caller), ids.get(c.target)):
                    gap = "other"
                if gap == "bound":
                    bound_sites[c.kind] += 1
                outcomes.add(gap)
        results.append("bound" if "bound" in outcomes else "+".join(sorted(outcomes)) or "absent")
    print(root.name, "bound labelled sites", dict(bound_sites))
    return results


def install_tools(cache: Path, data: Path, roslyn: Path | None) -> None:
    previous = cache / "cycle33"
    rust = cache / "cycle09"
    modules = cache / "cycle31/tools/node_modules"
    (data / "bin").mkdir(parents=True)
    shutil.copy(previous / "go/go-evidence", data / "bin/synapse-go")
    shutil.copy(rust / "bin/rust-analyzer", data / "bin/rust-analyzer")
    shutil.copytree(rust / "batch/node_modules", data / "scip/node_modules")
    shutil.copytree(roslyn or previous / "csharp/out/bin/RoslynProject/release", data / "roslyn")
    shutil.copytree(modules / "typescript", data / "typescript/node_modules/typescript")
    shutil.copy(Path("backends/typescript/calls.cjs"), data / "typescript/calls.cjs")
    shutil.copytree(cache / "cycle32/tools/node_modules/pyright", data / "pyright")


def prepare(cache: Path, base: Path, data: Path, roslyn: Path | None) -> tuple[Path, ...]:
    from research.navigation.native29 import serilog
    from research.navigation.native31 import codec

    install_tools(cache, data, roslyn)
    previous = cache / "cycle33"
    rust = cache / "cycle09"
    modules = cache / "cycle31/tools/node_modules"
    package = modules / "@jridgewell/sourcemap-codec"
    checkout = cache / "cycle05/roots/serilog-4.2.0"
    shutil.copytree(cache / "cycle21/roots/uuid", base / "go")
    (base / "go").chmod(0o700)
    shutil.copytree(rust / "crates/matchit-0.8.4", base / "rust")
    dotnet, node = shutil.which("dotnet"), shutil.which("node")
    assert dotnet and node
    serilog(base / "csharp", Path(dotnet), checkout)
    codec(base / "typescript", package, modules / "typescript", Path(node))
    shutil.copytree(
        previous / "real", base / "python", ignore=shutil.ignore_patterns("__pycache__")
    )

    original = shutil.copytree(checkout, base / "serilog")
    dist = shutil.copytree(package, base / "dist")
    plain = base / "idna"
    shutil.copytree(base / "python/idna", plain / "idna")
    deps = shutil.copytree(base / "typescript", base / "deps")
    shutil.copytree(modules, deps / "node_modules")
    env = shutil.copytree(base / "python", base / "env")
    (env / ".venv").mkdir()
    shutil.copy(previous / "venv/pyvenv.cfg", env / ".venv/pyvenv.cfg")
    return original, original / "src/Serilog", dist, plain, deps, env


async def run(
    cache: Path, base: Path, python: Path | None = None, roslyn: Path | None = None
) -> None:
    from research.navigation.native26 import session

    python = python or cache / "cycle33/venv/bin/python"
    data = base / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    for root in prepare(cache, base, data, roslyn):
        async with session(python, root, root, False):
            print("structural", root.relative_to(base))

    rows = labels()
    for language in dict.fromkeys(c.language for c in rows):
        root = base / language
        cases = [c for c in rows if c.language == language]
        for case in cases:
            validate(root, case)
        ids: dict[str, str] = {}
        try:
            structural = await paths(python, root, cases, False, ids)
            verified = await paths(python, root, cases, True, ids)
            facts = evidence(root, cases, ids)
            for c, s, v, f in zip(cases, structural, verified, facts, strict=True):
                print("case", language, c.kind, c.caller, c.target, s, v, f, sep="\t")
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        wheel_python = Path(sys.argv[2]).absolute() if len(sys.argv) > 2 else None
        helper = Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else None
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve(), wheel_python, helper))
