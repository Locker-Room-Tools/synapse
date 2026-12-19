"""Exercise the installed stdio server on trusted Python projects with external Pyright."""

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from research.navigation.native18 import elapsed
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route, unavailable
from research.navigation.native31 import stalled_node
from research.navigation.native32 import (
    CLIENT,
    CONFIG,
    EXPORT,
    GREEN,
    LEFT,
    RIGHT,
    TARGETS,
    fixture,
)
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_root, db_file_path


async def cold_project(python: Path, root: Path, checkout: Path) -> None:
    assert (checkout / "package_data.py").read_text().strip() == '__version__ = "3.18"'
    shutil.copytree(checkout, root / "idna", ignore=shutil.ignore_patterns("__pycache__"))
    config = json.loads(LEFT)
    del config["extraPaths"]
    (root / CONFIG).write_text(json.dumps(config))
    assert not db_file_path(root).exists()
    async with session(python, root, root, True) as client:
        terms = ["_is_script", "intranges_contain", "_encode_range"]
        ids = orient_handles(await call(client, None, terms=terms))
        chain = [
            ids[terms[0], "idna/core.py", 58],
            ids[terms[1], "idna/intranges.py", 40],
            ids[terms[2], "idna/intranges.py", 32],
        ]
        first = await route(client, chain, [59, 42], "Pyright")
        print("cold idna _is_script -> intranges_contain -> _encode_range")
        pair = [chain[0], chain[-1]]
        file = root / "idna/core.py"
        before = "intranges_contain(ord(cp), idnadata.scripts[script])"
        text = file.read_text()
        assert text.count(before) == 1
        after = f"bool({before})"
        start = monotonic()
        save(file, text.replace(before, after))
        await unavailable(client, pair)
        async with asyncio.timeout(10):
            while True:
                result = json.loads(await call(client, None, symbols=[chain[0]], focus="source"))
                if result["symbols"] and after in result["symbols"][0].get("src", {}).get(
                    "text", ""
                ):
                    break
                await asyncio.sleep(0.02)
        source = elapsed(start)
        second = await route(client, chain, [59, 42], "Pyright")
        verified = elapsed(start)
        assert second != first
        reply = json.loads(await call(client, None, symbols=pair, mode="path"))
        assert reply["hops"][0]["column"] == 17, reply
        print("idna source and verified path ms", source, verified)


async def exercise(python: Path, node: Path, package: Path, checkout: Path, base: Path) -> None:
    root, real = base / "fixture", base / "real"
    fixture(root)
    config, export = root / CONFIG, root / EXPORT
    sentinel = base / "executed"
    (root / "sitecustomize.py").write_text(f"open({str(sentinel)!r},'w').close()\n")
    caller = (root / CLIENT).read_bytes()
    try:
        async with session(python, root, root, False):
            pass
        shutil.copytree(package, data_root() / "pyright")
        async with session(python, root, base, False):
            pass
        for path in (root / "tsconfig.json", root / "pyvenv.cfg"):
            path.touch()
            async with session(python, root, root, False):
                pass
            path.unlink()
        (base / "outside.py").touch()
        link = root / "linked.py"
        link.symlink_to(base / "outside.py")
        async with session(python, root, root, False):
            pass
        link.unlink()
        for change in (dict(extraPaths=["../"]), dict(venv=".venv"), dict(extends="../base.json")):
            save(config, json.dumps(json.loads(LEFT) | change))
            async with session(python, root, root, False):
                pass
        save(config, LEFT)
        print(
            "missing tools, parent grant, mixed manifests, venv, link and "
            "unsupported config structural"
        )
        await cold_project(python, real, checkout)

        async with session(python, root, None, False) as plain:
            terms = ["entry", "bridge", "work", "typed", "controls", "unused"]
            page = await call(plain, None, terms=terms)
            ids = orient_handles(page)
            ids.update(
                orient_handles(
                    await call(plain, None, terms=["convert", "ping", "wrapped", "stubbed"])
                )
            )
            entry, bridge, typed, unused, controls = [
                ids[name, CLIENT, line]
                for name, line in zip(
                    ("entry", "bridge", "typed", "unused", "controls"), (4, 5, 7, 8, 9), strict=True
                )
            ]
            targets = {name: ids["work", file, 1] for name, file in TARGETS.items()}
            pair = [entry, targets["blue"]]
            baseline = await call(plain, None, symbols=pair, mode="path")
            assert json.loads(baseline)["coverage"]["scope"] == "indexed-exact-scoped-calls"
            generations = set()
            async with session(python, root, root, True) as client:
                assert (await client.list_tools()).tools == (await plain.list_tools()).tools
                assert await call(client, None, terms=terms) == page

                async def check(color: str, *, stub: bool = True) -> None:
                    generation = await route(
                        client, [entry, bridge, targets[color]], [4, 6], "Pyright"
                    )
                    assert generation not in generations
                    generations.add(generation)
                    assert (
                        await route(
                            client, [typed, ids["convert", "support.py", 6]], [7], "Pyright"
                        )
                        == generation
                    )
                    negatives = [
                        [entry, target] for name, target in targets.items() if name != color
                    ]
                    negatives.extend([typed, ids["convert", "support.py", line]] for line in (3, 5))
                    negatives.extend(
                        [controls, ids["ping", "support.py", line]] for line in (8, 10, 12)
                    )
                    negatives.extend(
                        [[controls, unused], [controls, ids["wrapped", "support.py", 15]]]
                    )
                    stub_pair = [controls, ids["stubbed", "library.py", 1]]
                    if stub:
                        negatives.append(stub_pair)
                    else:
                        assert await route(client, stub_pair, [15], "Pyright") == generation
                    for keys in negatives:
                        result = json.loads(await call(client, None, symbols=keys, mode="path"))
                        assert (
                            result["status"] == "not-found"
                            and result["coverage"]["generation"] == generation
                        ), result

                await check("blue")
                save(export, GREEN)
                await unavailable(client, pair)
                await check("green")
                save(config, RIGHT)
                await unavailable(client, pair)
                await check("red")
                stub = root / "library.pyi"
                declaration = stub.read_text()
                stub.unlink()
                await unavailable(client, pair)
                await check("red", stub=False)
                save(stub, declaration)
                await unavailable(client, pair)
                await check("red")
                print("alias, overload, stub, search path and exclusions verified")
                right = root / "right/delivery/__init__.py"
                original = right.read_text()
                save(right, "from .missing import work as execute\n")
                for _ in range(12):
                    await unavailable(client, pair)
                    await asyncio.sleep(0.1)
                save(right, original)
                await check("red")
                save(config, LEFT)
                await check("green")
                env = root / ".venv"
                env.mkdir()
                await unavailable(client, pair)
                env.rmdir()
                await check("green")
                assert (root / CLIENT).read_bytes() == caller
                print(
                    "failed import and local environment withdrawn and recovered",
                    len(generations),
                    "generations",
                )
            async with stalled_node(python, root, node, pair, config, RIGHT):
                assert await call(plain, None, symbols=pair, mode="path") == baseline
            async with session(python, root, root, True) as fresh:
                assert (
                    await route(fresh, [entry, bridge, targets["red"]], [4, 6], "Pyright")
                    not in generations
                )
            assert await call(plain, None, symbols=pair, mode="path") == baseline
            assert not sentinel.exists()
            print("edit and EOF cancelled workers, peer and restart verified, marker absent")
    finally:
        for folder in (root, real):
            request_watch_stop(folder)
            assert wait_for_watch_to_stop(folder)


async def run() -> None:
    python, node, package, checkout = [Path(arg).absolute() for arg in sys.argv[1:]]
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WATCH_EVENTS="1",
        ):
            async with asyncio.timeout(180):
                await exercise(python, node, package, checkout, base)


if __name__ == "__main__":
    asyncio.run(run())
