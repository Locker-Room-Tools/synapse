"""Compare host Python environments against one unchanged, trusted offline fixture."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp import ClientSession

from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native27 import route, unavailable
from research.navigation.native32 import CLIENT, CONFIG
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop

LOCAL = "synapse48_local.py"
PACKAGE = "synapse48_choice"
SOURCE = """from synapse48_choice import pick
from synapse48_local import shared

def common() -> int:
    return shared()

def choose() -> int:
    return pick()
"""
TARGETS = """def shared() -> int: return 1
def blue() -> int: return 11
def green() -> int: return 22
"""
RUNTIME = """import json, sys
sys.path.insert(0, ".")
try:
    import client, synapse48_choice
except ModuleNotFoundError as e:
    assert e.name == "synapse48_choice"
    print("null")
else:
    print(json.dumps([client.common(), client.choose(), client.pick.__name__,
                      synapse48_choice.__file__]))
"""


def export(color: str) -> str:
    return f'from synapse48_local import {color} as pick\n__all__ = ["pick"]\n'


def host(folder: Path, wheel: Path, color: str) -> tuple[Path, Path]:
    subprocess.run(["uv", "venv", "--offline", "--python", sys.executable, folder], check=True)
    python = folder / "bin/python"
    subprocess.run(
        ["uv", "pip", "install", "--offline", "--python", python, wheel, "watchfiles"], check=True
    )
    site = subprocess.check_output(
        [python, "-I", "-c", 'import sysconfig; print(sysconfig.get_path("purelib"))'],
        text=True,
    ).strip()
    package = Path(site) / PACKAGE
    assert package.resolve().is_relative_to(folder)
    package.mkdir()
    (package / "py.typed").touch()
    (package / "__init__.py").write_text(export(color))
    return python, package


def runtime(root: Path, python: Path, package: Path, color: str | None) -> None:
    result = json.loads(subprocess.check_output([python, "-I", "-B", "-c", RUNTIME], cwd=root))
    print("CPython", python, result)
    if color is None:
        assert result is None
    else:
        assert result == [1, {"blue": 11, "green": 22}[color], color, str(package / "__init__.py")]


def paths(
    root: Path, cli: Path, python: Path, package: Path, selected: str | None = "__init__.py"
) -> None:
    env = dict(os.environ, PYTHONNOUSERSITE="1", PYTHONSAFEPATH="1")
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
        env.pop(key, None)
    check = subprocess.run(
        ["node", cli, "--pythonpath", python, "--verbose", "--dependencies", "--project", root],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    print(check.stdout)
    missing = selected is None
    assert check.returncode == int(missing), check.stderr
    search = [line.strip() for line in check.stdout.split("Search paths:")[1].splitlines()]
    assert search.index(str(root)) < search.index(str(package.parent))
    assert ("reportMissingImports" in check.stdout) == missing
    imports = check.stdout.split("\nclient.py\n")[1].split(" Imported by")[0].splitlines()
    for name in ("__init__.py", "__init__.pyi"):
        assert ((package / name).as_uri() in {s.strip() for s in imports}) == (name == selected)


async def exercise(root: Path, blue: Path, package: Path, green: Path, cli: Path) -> None:
    original = {f.name: f.read_bytes() for f in root.iterdir()}
    async with session(blue, root, None, False) as plain:
        terms = ["choose", "common", "shared", "blue", "green"]
        ids = orient_handles(await call(plain, None, terms=terms))
        common = [ids["common", CLIENT, 4], ids["shared", LOCAL, 1]]
        choose = ids["choose", CLIENT, 7]
        targets = {"blue": ids["blue", LOCAL, 2], "green": ids["green", LOCAL, 3]}
        baseline = await call(plain, None, symbols=common, mode="path")
        assert json.loads(baseline)["coverage"]["scope"] == "indexed-exact-scoped-calls"
        assert json.loads(baseline)["status"] == "found"

        async def verify(client: ClientSession, color: str) -> str:
            generation = await route(client, common, [5], "Pyright")
            assert await route(client, [choose, targets[color]], [8], "Pyright") == generation
            other = targets["green" if color == "blue" else "blue"]
            page = json.loads(await call(client, None, symbols=[choose, other], mode="path"))
            assert page["status"] == "not-found" and page["coverage"]["generation"] == generation
            assert not page["coverage"]["limits_hit"]
            print("verified", color, generation)
            return generation

        with patch.dict(
            os.environ, VIRTUAL_ENV=str(green.parent.parent), PYTHONPATH=str(package.parent)
        ):
            async with session(blue, root, root, True) as live:
                first = await verify(live, "blue")
                async with session(green, root, root, True) as second:
                    await verify(second, "green")
                    assert await verify(live, "blue") == first
                stub = package / "__init__.pyi"
                stub.write_text(export("green"))
                runtime(root, blue, package, "blue")
                paths(root, cli, blue, package, stub.name)
                async with session(blue, root, root, True) as shadow:
                    await verify(shadow, "green")
                print("stub selected green, CPython executed blue")
                stub.unlink()
                save(package / "__init__.py", export("green"))
                runtime(root, blue, package, "green")
                paths(root, cli, blue, package)
                async with session(blue, root, root, True) as restart:
                    await verify(restart, "green")
                assert await verify(live, "blue") == first
                print("previous answer survived external replacement")
                hidden = package.rename(package.with_name("hidden"))
                runtime(root, blue, package, None)
                paths(root, cli, blue, package, None)
                async with session(blue, root, root, True) as missing:
                    for _ in range(24):
                        await unavailable(missing, common)
                        await unavailable(missing, [choose, targets["green"]])
                        await asyncio.sleep(0.1)
                assert await verify(live, "blue") == first
                print("previous answer survived external removal")
                assert {f.name: f.read_bytes() for f in root.iterdir() if f.is_file()} == original

                env = root / ".venv"
                marker = root.parent / "executed"
                shim = env / "bin/python"
                shim.parent.mkdir(parents=True)
                shim.write_text(f'#!/bin/sh\ntouch "{marker}"\nexit 1\n')
                shim.chmod(0o700)
                (env / "pyvenv.cfg").touch()
                await unavailable(live, common)
                async with session(blue, root, root, False) as local:
                    assert await call(local, None, symbols=common, mode="path") == baseline
                hidden.rename(package)
                shutil.rmtree(env)
                assert await verify(live, "green") != first
                assert not marker.exists()
                assert await call(plain, None, symbols=common, mode="path") == baseline
                print("local venv structural, marker absent, recovery verified")


async def run(cache: Path, base: Path) -> None:
    (wheel,) = (cache / "cycle46/dist").glob("*.whl")
    blue, package = host(base / "blue", wheel, "blue")
    green, other = host(base / "green", wheel, "green")
    tools = shutil.copytree(cache / "cycle32/tools/node_modules/pyright", base / "data/pyright")
    cli = tools / "index.js"
    root = base / "project"
    root.mkdir()
    (root / CLIENT).write_text(SOURCE)
    (root / LOCAL).write_text(TARGETS)
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    (root / CONFIG).write_text(json.dumps(dict(pythonVersion=version, typeCheckingMode="basic")))
    for python, dependency, color in [(blue, package, "blue"), (green, other, "green")]:
        runtime(root, python, dependency, color)
        paths(root, cli, python, dependency)
    with patch.dict(
        os.environ,
        SYNAPSE_DATA_DIR=str(base / "data"),
        SYNAPSE_SHARED_WATCH="1",
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
        SYNAPSE_WATCH_EVENTS="1",
    ):
        try:
            async with asyncio.timeout(150):
                await exercise(root, blue, package, green, cli)
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(run(Path(sys.argv[1]).resolve(), Path(tmp).resolve()))
