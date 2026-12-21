"""Replay mixed roots against the cycle 64 wheel, optionally observing helper launches."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native51 import visible
from research.navigation.native60 import verify_path
from research.navigation.native63 import ENTRY, PROVIDERS, fixture
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop


async def pair(client: ClientSession, file: str, root: Path | None = None) -> list[str]:
    page = await call(client, root, terms=["Start", "Leaf"], path_scope=file)
    ids = orient_handles(page)
    return [ids["Start", file, 3], ids["Leaf", file, 2 if file.endswith(".go") else 1]]


async def structural(
    client: ClientSession, keys: list[str], root: Path | None = None, *, found: bool = True
) -> None:
    page = json.loads(await call(client, root, symbols=keys, mode="path", focus="source"))
    assert page["coverage"]["scope"] == "indexed-exact-scoped-calls", page
    assert page["status"] == ("found" if found else "not-found"), page
    if found:
        assert [node["h"] for node in page["nodes"]] == keys and page["src"], page
    else:
        assert not {"src", "nodes", "hops"}.intersection(page)


async def matrix(client: ClientSession, pairs: list[list[str]]) -> None:
    assert len({key for keys in pairs for key in keys}) == 2 * len(pairs)
    for i, (start, _) in enumerate(pairs):
        for j, (_, leaf) in enumerate(pairs):
            await structural(client, [start, leaf], found=i == j)
    print("structural matrix", len(pairs), "local paths, no cross-project hits")


async def withheld(
    client: ClientSession,
    keys: list[str],
    generation: str | None = None,
    *,
    outside: tuple[str, ...] = (),
) -> str:
    raw = await call(client, None, symbols=keys, mode="path", focus="source")
    page = json.loads(raw)
    coverage = page["coverage"]
    assert coverage["scope"] == "verified-backend-calls" and not coverage["exhaustive"]
    assert not {"src", "nodes", "hops"}.intersection(page), page
    if generation is None:
        assert page["status"] in ("stale", "unavailable") and "generation" not in coverage, page
    elif outside:
        assert page["status"] == "outside-build" and coverage["generation"] == generation, page
        assert coverage["outside_build"] == list(outside) and not page["payload_complete"]
    else:
        assert page["status"] == "not-found" and coverage["generation"] == generation, page
    print("withheld", page["status"])
    return raw


async def run(
    cache: Path, base: Path, python: Path, trace: bool, *, membership: bool = False
) -> None:
    data = base / "data"
    os.environ.update(SYNAPSE_DATA_DIR=str(data), REPLAY_OBSERVE_ONLY="1")
    managed = data / "managed"
    (managed / "go/v1").mkdir(parents=True)
    shutil.copy(cache / "cycle33/go/go-evidence", managed / "go/v1/synapse-go")
    shutil.copytree(cache / "cycle32/tools/node_modules/pyright", managed / "python/v1")
    for store in managed.iterdir():
        (store / "active").write_text("v1")

    parent = base / "parent"
    roots = [parent / "a/go", parent / "b/go", parent / "c/python"]
    files = [fixture(root) for root in roots]
    go, other, py = roots
    link = base / "alias"
    link.symlink_to(go, target_is_directory=True)

    @asynccontextmanager
    async def open_root(
        label: str, root: Path, grant: Path, enabled: bool
    ) -> AsyncIterator[ClientSession]:
        log = base / f"{label}.jsonl"
        log.touch()
        os.environ["REPLAY_LOG"] = str(log)
        async with session(python, root, grant, enabled, entry=ENTRY if trace else None) as client:
            yield client
        if trace:
            commands = [json.loads(row) for row in log.read_text().splitlines()]
            runs = [row for row in commands if row[0] != "temp"]
            assert bool(runs) == enabled, runs
            assert all(Path(row[0]) == managed / root.resolve().name / "v1" for row in runs)
            launches = [Path(row[-1]).name for row in runs]
            if enabled:
                if root.resolve().name == "go":
                    assert "--info" in launches and "synapse-go" in launches
                else:
                    assert "--version" in launches and "--stdio" in launches
            print(label, "launches", launches)

    try:
        async with open_root("parent", parent, parent, False) as top:
            pairs = [await pair(top, str(file.relative_to(parent))) for file in files]
            await matrix(top, pairs)
            await structural(top, await pair(top, "probe.go", go), go)
            async with AsyncExitStack() as stack:
                clients = [
                    await stack.enter_async_context(open_root(f"child{i}", root, root, True))
                    for i, root in enumerate(roots)
                ]
                keys = [await pair(c, f.name) for c, f in zip(clients, files, strict=True)]

                async def check(i: int, n: int) -> str:
                    text = f"Leaf() + {n}"
                    await visible(top, pairs[i][0], text)
                    return await verify_path(clients[i], keys[i], 3, PROVIDERS[roots[i].name], text)

                generations = [await check(i, 0) for i in range(3)]
                await structural(clients[0], keys[1], other)
                for i, file in enumerate(files):
                    save(file, file.read_text().replace("+ 0", f"+ {i + 1}"))
                    for j, previous in enumerate(generations):
                        current = await check(j, j + 1 if j <= i else 0)
                        assert (current != previous) == (i == j)
                        generations[j] = current
                    print("edited", i, "only its generation changed")
                await matrix(top, pairs)

        for label, root, grant in (
            ("parent-grant", go, parent),
            ("sibling-grant", go, other),
            ("alias-grant", link, link),
        ):
            async with open_root(label, root, grant, False) as plain:
                await structural(plain, await pair(plain, "probe.go"))

        second = go / "pyrightconfig.json"
        shutil.copy(files[2], go)
        async with open_root("canonical", link, go, True) as active:
            path = await pair(active, "probe.go")
            first = await verify_path(active, path, 3, PROVIDERS["go"], "Leaf() + 1")
            await structural(active, await pair(active, "probe.py"))
            shutil.copy(py / second.name, second)
            await withheld(active, path)
            save(files[0], files[0].read_text().replace("+ 1", "+ 4"))
            await visible(active, path[0], "Leaf() + 4")
            await withheld(active, path)
            second.unlink()
            assert await verify_path(active, path, 3, PROVIDERS["go"], "Leaf() + 4") != first

        shutil.copy(py / second.name, second)
        async with open_root("mixed", go, go, False) as mixed:
            a = await pair(mixed, "probe.go")
            b = await pair(mixed, "probe.py")
            await matrix(mixed, [a, b])
            second.unlink()
            save(files[0], files[0].read_text().replace("+ 4", "+ 5"))
            await visible(mixed, a[0], "Leaf() + 5")
            await structural(mixed, a)
        async with open_root("restart", go, go, True) as restarted:
            await verify_path(
                restarted, await pair(restarted, "probe.go"), 3, PROVIDERS["go"], "Leaf() + 5"
            )
        nested = fixture(go / "sub/go")
        roots.append(nested.parent)
        for directory in (go, nested.parent):
            listed = subprocess.check_output(
                ["go", "list", "-f", "{{.Dir}}", "./..."], cwd=directory, text=True
            )
            assert listed.splitlines() == [str(directory)], listed
        async with (
            open_root("outer", go, go, True) as outer,
            open_root("inner", nested.parent, nested.parent, True) as inner,
        ):
            outer_keys = await pair(outer, "probe.go")
            inner_keys = await pair(outer, str(nested.relative_to(go)))
            direct = await pair(inner, "probe.go")
            previous = ""
            for n in (0, 6):
                if n:
                    save(nested, nested.read_text().replace("+ 0", "+ 6"))
                text = f"Leaf() + {n}"
                await visible(outer, inner_keys[0], text)
                await verify_path(inner, direct, 3, PROVIDERS["go"], text)
                current = await verify_path(outer, outer_keys, 3, PROVIDERS["go"], "Leaf() + 5")
                assert current != previous
                previous = current
                missing = await withheld(outer, outer_keys[::-1], current)
                inner_result = await withheld(
                    outer, inner_keys, current, outside=("start", "end") if membership else ()
                )
                assert (inner_result != missing) == membership
                await withheld(
                    outer,
                    [outer_keys[0], inner_keys[1]],
                    current,
                    outside=("end",) if membership else (),
                )
                print(
                    "nested edit", n, "distinct exclusion", membership, "outer generation", current
                )
    finally:
        for root in [parent, *roots]:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(
            run(
                Path(sys.argv[1]).resolve(),
                Path(tmp).resolve(),
                Path(sys.argv[2]).absolute(),
                "--trace" in sys.argv,
            )
        )
