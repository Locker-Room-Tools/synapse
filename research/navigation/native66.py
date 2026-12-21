"""Compare Go path coverage on the installed wheel and a disposable patched copy."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native34 import labels, paths, validate
from research.navigation.native51 import visible
from research.navigation.native60 import verify_path
from research.navigation.native63 import fixture
from research.navigation.native65 import pair, withheld
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

WRAPPER = """#!/bin/sh
set -eu
echo "${1-export}" >> launches
if [ "$#" -eq 0 ] && [ -f fail ]; then
    cat >/dev/null
    echo '{"Gap":"forced export failure"}'
    touch failed
    exit 0
fi
exec ./go-evidence "$@"
"""
TAGGED = "//go:build cycle66\n\npackage probe\nfunc Tagged() int { return Start() }\n"


def compiled(root: Path, expected: set[str]) -> None:
    raw = subprocess.check_output(
        [
            "go",
            "list",
            "-compiled",
            "-f",
            "{{range .CompiledGoFiles}}{{println .}}{{end}}",
            "./...",
        ],
        text=True,
        cwd=root,
    )
    assert set(raw.split()) == expected, raw


async def replay(
    python: Path, binary: Path, base: Path, candidate: bool, *, outside_status: str = "unavailable"
) -> list[str]:
    root = base / "go"
    source = fixture(root)
    nested = fixture(root / "sub/go")
    (root / "quiet.go").write_text("package probe\nfunc Quiet() int { return 7 }\n")
    (root / "entry.go").write_text("package probe\nfunc Entry() int { return Start() }\n")
    tag = root / "tag.go"
    tag.write_text(TAGGED)
    included = {"probe.go", "entry.go", "quiet.go"}
    compiled(root, included)
    compiled(nested.parent, {"probe.go"})

    data = base / "data"
    os.environ["SYNAPSE_DATA_DIR"] = str(data)
    tools = data / "bin"
    tools.mkdir(parents=True)
    shutil.copy(binary, tools / "go-evidence")
    wrapper = tools / "synapse-go"
    wrapper.write_text(WRAPPER)
    wrapper.chmod(0o700)
    log = tools / "launches"
    controls: list[str] = []
    try:
        async with session(python, root, root, True) as client:
            start, leaf = await pair(client, "probe.go")
            inner = await pair(client, "sub/go/probe.go")
            ids = orient_handles(await call(client, None, terms=["Entry", "Quiet", "Tagged"]))
            entry = ids["Entry", "entry.go", 2]
            quiet = ids["Quiet", "quiet.go", 2]
            tagged = ids["Tagged", "tag.go", 4]
            direct = [start, leaf]
            generation = await verify_path(client, direct, 3, "go/packages", "Leaf() + 0")

            async def check(keys: list[str], status: str, outside: str = "") -> str:
                raw = await call(client, None, symbols=keys, mode="path", focus="source")
                page = json.loads(raw)
                coverage = page["coverage"]
                assert coverage["scope"] == "verified-backend-calls" and not coverage["exhaustive"]
                assert (
                    coverage["generation"] == generation and coverage["provider"] == "go/packages"
                )
                if candidate and outside:
                    assert page["status"] == outside_status and not page["payload_complete"], page
                    assert coverage["outside_build"] == outside.split() and coverage["visited"] == 0
                else:
                    assert page["status"] == status and "outside_build" not in coverage, page
                if status == "found":
                    assert [n["h"] for n in page["nodes"]] == keys and page["src"]
                    assert all(hop["res"] == "backend" for hop in page["hops"])
                else:
                    assert not {"src", "nodes", "hops"}.intersection(page)
                if not outside:
                    controls.append(raw.replace(generation, "GEN"))
                return raw

            before = log.read_text()
            await check(direct, "found")
            await check([entry, start, leaf], "found")
            reverse = await check([leaf, start], "not-found")
            await check([quiet, start], "not-found")
            await check([start, quiet], "not-found")
            await check([entry, quiet, leaf], "not-found")
            await check([start, start], "same-symbol")
            await check(["s_" + "Z" * 22, leaf], "unknown-symbol")
            miss = await check(inner, "not-found", "start end")
            assert (reverse != miss) == candidate
            await check([tagged, start], "not-found", "start")
            await check([start, inner[1]], "not-found", "end")
            await check([entry, tagged, leaf], "not-found", "via")
            await check([inner[0], tagged, inner[1]], "not-found", "start via end")
            assert log.read_text() == before
            print("candidate", candidate, "nested vs reverse identical", reverse == miss)

            save(tag, TAGGED.replace("cycle66", "!cycle66"))
            compiled(root, included | {"tag.go"})
            previous = generation
            generation = await verify_path(
                client, [tagged, start], 4, "go/packages", "return Start()"
            )
            assert generation != previous
            await check([tagged, start, leaf], "found")
            await check(inner, "not-found", "start end")

            second = root / "pyrightconfig.json"
            second.write_text("{}")
            assert "outside_build" not in await withheld(client, inner)
            save(source, source.read_text().replace("+ 0", "+ 1"))
            await visible(client, start, "Leaf() + 1")
            assert "outside_build" not in await withheld(client, direct)
            (tools / "fail").touch()
            second.unlink()
            async with asyncio.timeout(10):
                while not (tools / "failed").exists():
                    await asyncio.sleep(0.03)
            assert "outside_build" not in await withheld(client, inner)
            assert "outside_build" not in await withheld(client, direct)
            (tools / "fail").unlink()
            save(tag, TAGGED)
            compiled(root, included)
            previous = generation
            generation = await verify_path(client, direct, 3, "go/packages", "Leaf() + 1")
            assert generation != previous
            await check([tagged, start], "not-found", "start")
            await check(direct, "found")
            launches = log.read_text().split()
            assert launches == ["--info"] + ["--describe", "export"] * 4, launches
            print("launches", launches)
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
    return controls


async def run(
    control: Path, candidate: Path, binary: Path, uuid: Path, *, outside_status: str = "unavailable"
) -> None:
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        original = await replay(control, binary, base / "control", False)
        patched = await replay(
            candidate, binary, base / "candidate", True, outside_status=outside_status
        )
        assert original == patched, [
            (a, b) for a, b in zip(original, patched, strict=True) if a != b
        ][:1]
        print(len(original), "unchanged controls after normalizing generation")

        root = base / "uuid"
        shutil.copytree(uuid, root)
        root.chmod(0o700)
        data = base / "uuid-data"
        os.environ["SYNAPSE_DATA_DIR"] = str(data)
        (data / "bin").mkdir(parents=True)
        shutil.copy(binary, data / "bin/synapse-go")
        cases = [case for case in labels() if case.language == "go"]
        for case in cases:
            validate(root, case)
        try:
            expected = await paths(control, root, cases, True, {})
            assert expected.count("hit") == 48 and expected.count("miss") == 2
            assert await paths(candidate, root, cases, True, {}) == expected
            print(len(cases), "unchanged UUID outcomes")
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    asyncio.run(run(*(Path(arg).absolute() for arg in sys.argv[1:])))
