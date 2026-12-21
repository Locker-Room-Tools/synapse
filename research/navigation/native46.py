"""Replay Serilog's shared bodies and configuration-only edits through installed stdio."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import unavailable
from research.navigation.native29 import restore, route, serilog
from research.navigation.native36 import PROJECT
from synapse.core.index import SymbolIndex, symbol_handle
from synapse.core.indexing import index_workspace
from synapse.core.semantics import bind
from synapse.core.watch import project_workspace, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_path

SOURCE = """namespace Demo;
class Program
{
#if FEATURE_SPAN
    static int Run(System.ReadOnlySpan<char> value)
#else
    static int Run(string value)
#endif
    {
        return /* 🧭 */ Pick(value);
    }

    static int Pick(System.ReadOnlySpan<char> value) => 11;
    static int Pick(string value) => 22;
    static int Start() => Run("ok") + Zero();
    static int Zero() => 0;
    static void Main() => System.Console.WriteLine(Start());
}
"""
ON = PROJECT.replace(
    "<PropertyGroup>", "<PropertyGroup><DefineConstants>FEATURE_SPAN</DefineConstants>"
)
SITES = {
    "Capturing/MessageTemplateProcessor.cs": {35: 30, 36: 30},
    "Capturing/PropertyBinder.cs": {
        46: 38,
        52: 38,
        54: 38,
        66: 58,
        69: 58,
        71: 58,
        78: 58,
        86: 58,
        108: 95,
        116: 95,
        121: 95,
    },
}


def audit(root: Path, enabled: bool) -> None:
    with patch.dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root)):
        host = project_workspace(root)
    assert host
    deadline = time.monotonic() + 120
    with host.watch(events=False):
        while (batch := host.calls()) is None:
            assert not host.error and time.monotonic() < deadline, host.error
            time.sleep(0.1)
        assert host.current() == batch.snapshot
    found = set()
    with SymbolIndex(db_path(root), read_only=True).read_session() as reads:
        symbols = {f: {s.start_line: s for s in reads.list_symbols_for_file(f)} for f in SITES}
        for _, fact in batch.outgoing:
            bound = bind(reads, fact, batch.snapshot)
            assert bound.call_site and bound.owner_handle and bound.handle, (fact.site, bound.gap)
            file, line = fact.site.file, bound.call_site.start_line
            if file not in SITES or line is None or line not in SITES[file]:
                continue
            assert fact.shared_body and fact.owner
            header = SITES[file][line]
            owner = symbols[file][header if enabled else header + 2]
            assert owner.start_byte <= fact.owner.start < fact.owner.end <= owner.end_byte
            assert (
                bound.owner_handle == symbol_handle(owner.id)
                and bound.call_site.from_symbol_id == owner.id
            )
            assert bool(bound.source_owner) == enabled
            if enabled:
                assert bind(reads, replace(fact, shared_body=None), batch.snapshot).gap == "invalid"
            found.add((file, line))
    assert found == {(f, line) for f, lines in SITES.items() for line in lines}
    print("Serilog", enabled, len(found), len(batch.outgoing))


def fixture(root: Path, dotnet: Path) -> None:
    root.mkdir()
    (root / "App.csproj").write_text(ON)
    (root / "Program.cs").write_bytes(SOURCE.replace("\n", "\r\n").encode("utf-8-sig"))
    restore(root, dotnet)


async def exercise(root: Path, python: Path) -> None:
    project = root / "App.csproj"
    raw = (root / "Program.cs").read_bytes()
    async with (
        session(python, root, None, False) as plain,
        session(python, root, root, True) as active,
    ):
        keys = orient_handles(await call(plain, None, terms=["Start", "Run", "Pick"]))
        first, second, span, string, start = (
            keys[n, "Program.cs", lno]
            for n, lno in [("Run", 5), ("Run", 7), ("Pick", 13), ("Pick", 14), ("Start", 15)]
        )
        assert len({first, second, span, string, start}) == 5
        baseline = await call(plain, None, symbols=[first, span], mode="path")
        seen: set[str] = set()
        for config, owner, other, target, wrong in [
            (ON, first, second, span, string),
            (PROJECT, second, first, string, span),
            (ON, first, second, span, string),
        ]:
            if seen:
                save(project, config)
                await unavailable(active, [other, wrong])
            generation = await route(active, [start, owner, target], [15, 10])
            assert generation not in seen
            seen.add(generation)
            reply = json.loads(
                await call(active, None, symbols=[owner, target], mode="path", focus="source")
            )
            (hop,) = reply["hops"]
            assert (hop["line"], hop["column"], hop["res"]) == (10, 27, "backend")
            (excerpt,) = reply["src"]
            assert "Pick(value)" in excerpt["text"] and "source_rejected" not in hop
            if owner == first:
                assert excerpt["lines"] == [9, 11]
            for a, b in [
                (start, other),
                (owner, wrong),
                (other, target),
                (other, wrong),
                (start, wrong),
            ]:
                page = json.loads(await call(active, None, symbols=[a, b], mode="path"))
                assert (
                    page["status"] == "not-found" and page["coverage"]["generation"] == generation
                ), page
                assert not page["coverage"]["limits_hit"]
            assert await call(plain, None, symbols=[first, span], mode="path") == baseline
            assert (root / "Program.cs").read_bytes() == raw
            print("verified", len(seen), reply["nodes"][0]["line"], reply["nodes"][1]["line"])


def run(cache: Path, base: Path) -> None:
    tool = shutil.which("dotnet")
    assert tool
    dotnet = Path(tool)
    build = cache / "cycle46"
    os.environ.update(
        SYNAPSE_DATA_DIR=str(base / "data"),
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_SHARED_WATCH="1",
        SYNAPSE_WATCH_EVENTS="1",
    )
    shutil.copytree(build / "csharp/out/bin/RoslynProject/release", base / "data/roslyn")
    compiled = base / "compiled"
    fixture(compiled, dotnet)
    for config, expected in [(ON, "11"), (PROJECT, "22")]:
        save(compiled / "App.csproj", config)
        subprocess.run(
            [dotnet, "build", "--no-restore", "--no-incremental", "-v:q"], cwd=compiled, check=True
        )
        assert (
            subprocess.check_output(
                [dotnet, compiled / "bin/Debug/net11.0/App.dll"], text=True
            ).strip()
            == expected
        )
    root = base / "live"
    fixture(root, dotnet)
    try:
        asyncio.run(exercise(root, build / "venv/bin/python"))
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    real = base / "serilog"
    serilog(real, dotnet, cache / "cycle05/roots/serilog-4.2.0")
    assert not index_workspace(real).failed_files
    audit(real, True)
    project = real / "Serilog.csproj"
    save(project, project.read_text().replace(";FEATURE_SPAN", ""))
    audit(real, False)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp).resolve())
