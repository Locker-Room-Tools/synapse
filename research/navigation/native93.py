"""Check offline grammar requirements through an installed CLI and MCP stdio."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent
from tree_sitter_language_pack import cache_dir, downloaded_languages

FILES = {
    "cs": "class Demo {\n static int csLeaf() => 1;\n static int csStart() => csLeaf();\n}\n",
    "go": "package demo\nfunc goLeaf() int { return 1 }\nfunc goStart() int { return goLeaf() }\n",
    "rs": "fn rsLeaf() -> u32 { 1 }\nfn rsStart() -> u32 { rsLeaf() }\n",
    "py": "def pyLeaf(): return 1\n\ndef pyStart(): return pyLeaf()\n",
    "ts": "function tsLeaf() { return 1 }\nfunction tsStart() { return tsLeaf() }\n",
    "tsx": "function tsxLeaf() { return 1 }\n"
    "function tsxStart() { return <div>{tsxLeaf()}</div> }\n",
    "java": "class Extra {\n static int javaLeaf() { return 1; }\n"
    " static int javaStart() { return javaLeaf(); }\n}\n",
}
LANG = {
    "cs": "csharp",
    "go": "go",
    "rs": "rust",
    "py": "python",
    "ts": "typescript",
    "tsx": "tsx",
    "java": "java",
}
MIXED = ("cs", "go", "rs", "py", "ts", "tsx")
PRIORITY = {LANG[ext] for ext in MIXED} - {"csharp"}


def seed(inputs: Path, cache: Path, names: set[str]) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    for name in sorted(names):
        (binary,) = [
            p
            for p in (inputs / "grammars").glob("*.dylib")
            if p.stem.removeprefix("libtree_sitter_").removesuffix("_orchard") == name
        ]
        shutil.copy2(binary, cache / binary.name)


def cli(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["synapse", *args], capture_output=True, text=True, timeout=60)


def doctor(root: Path, missing: set[str]) -> None:
    result = cli("doctor", "--path", root, "--json")
    checks = {c["name"]: c for c in json.loads(result.stdout)["checks"]}
    index = checks["index"]
    if missing:
        assert result.returncode == 1 and index["status"] == "fail", checks
        assert any(f"grammar '{name}' is not installed" in index["message"] for name in missing), (
            index
        )
        print("doctor", root.name, index["message"])
    else:
        assert result.returncode == 0 and all(c["status"] == "ok" for c in checks.values()), checks
        assert (
            checks["indexed_files"]["message"] == f"{len(list(root.glob('demo.*')))} files indexed"
        )
        print("doctor", root.name, checks["indexed_files"]["message"])


async def call(client: ClientSession, root: Path, **args: object) -> dict[str, Any]:
    name = "synapse_orient" if "terms" in args else "synapse_inspect"
    reply = await client.call_tool(name, dict(args, workspace_path=str(root)))
    (content,) = reply.content
    assert isinstance(content, TextContent)
    if reply.isError:
        return {"error": content.text}
    return dict(json.loads(content.text))


def rejected(page: dict[str, Any], missing: set[str]) -> None:
    names = ", ".join(sorted(missing))
    assert f"Missing tree-sitter grammars for this workspace: {names}." in page.get("error", ""), (
        page
    )
    assert "synapse grammars install" in page["error"]


async def evidence(client: ClientSession, root: Path, ext: str) -> list[str]:
    caller, target = ext + "Start", ext + "Leaf"
    page = await call(client, root, terms=[caller, target])
    languages = {LANG[p.suffix[1:]] for p in root.glob("demo.*")}
    assert page.get("payload_complete") and page["coverage"]["index"]["files"] == len(languages), (
        page
    )
    assert set(page["coverage"]["languages"]) == languages and not page["coverage"]["omitted"]
    matches = {}
    for row in page["matches"]:
        item = row if isinstance(row, dict) else dict(zip(page["match_fields"], row, strict=False))
        assert page["files"][item["f"]] == f"demo.{ext}"
        matches[item["n"]] = item["h"]
    keys = [matches[caller], matches[target]]
    source = await call(client, root, symbols=keys[:1], focus="source")
    assert target + "()" in source["symbols"][0]["src"]["text"], source
    path = await call(client, root, symbols=keys, mode="path", focus="source")
    coverage = path["coverage"]
    assert coverage["scope"] == "indexed-exact-scoped-calls" and not coverage["limits_hit"]
    assert not coverage["exhaustive"]
    if ext in ("tsx", "java"):
        assert path["status"] == "not-found" and not path.get("hops"), path
    else:
        assert path["status"] == "found" and [n["h"] for n in path["nodes"]] == keys, path
        assert target + "()" in json.dumps(path["src"])
    print("evidence", root.name, ext, keys, path["status"])
    return keys


async def addition(client: ClientSession, root: Path, inputs: Path, cache: Path) -> None:
    keys = await evidence(client, root, "cs")
    missing = "java" not in downloaded_languages()
    started = time.monotonic()
    (root / "demo.java").write_text(FILES["java"])
    first = await call(client, root, terms=["javaStart", "javaLeaf"])
    print(
        "first",
        first.get("coverage", {}).get("languages"),
        first.get("unmatched_terms"),
        first.get("error"),
    )
    if not first.get("matches") and "error" not in first:
        assert first["coverage"]["languages"] == ["csharp"]
        assert first["unmatched_terms"] == ["javaStart", "javaLeaf"]
    async with asyncio.timeout(25):
        while True:
            page = await call(client, root, terms=["javaStart", "javaLeaf"])
            if page.get("matches") or "error" in page:
                break
            await asyncio.sleep(0.5)
    elapsed = time.monotonic() - started
    status = json.loads(cli("watch", "status", "--workspace", root, "--json").stdout)
    print(
        "after poll",
        round(elapsed, 2),
        status["backend"],
        status["running"],
        status["errors"],
    )
    assert status["backend"] == "shared-polling" and status["running"] != missing, status
    if missing:
        assert any("grammar 'java' is not installed" in error for error in status["errors"])
        rejected(page, {"java"})
        rejected(await call(client, root, symbols=keys[:1], focus="source"), {"java"})
        doctor(root, {"java"})
        assert "java" not in downloaded_languages()
        seed(inputs, cache, {"java"})
        print("copied Java parser")
    await evidence(client, root, "java")
    assert await evidence(client, root, "cs") == keys
    doctor(root, set())


async def main(inputs: Path, arm: str) -> None:
    assert sys.flags.isolated and Path(sys.prefix) == Path.cwd() / "venv"
    assert shutil.which("synapse") == str(Path(sys.prefix) / "bin/synapse")
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(Path.cwd() / "home") and not downloaded_languages()
    if arm == "full":
        shutil.copytree(inputs / "grammars", cache, dirs_exist_ok=True)
    else:
        seed(inputs, cache, {"priority": PRIORITY, "ts": {"typescript"}, "empty": set()}[arm])
    installed = set(downloaded_languages())
    # The pack also reports aliases. Count the binaries independently.
    binaries = list(cache.glob("*.dylib"))
    assert len(binaries) == {"full": 67, "priority": 5, "ts": 1, "empty": 0}[arm]
    print(
        "cache",
        arm,
        len(binaries),
        sum(f.stat().st_size for f in binaries),
        "names",
        len(installed),
    )
    install = cli("install", "codex", "--offline")
    print("install", install.returncode, install.stderr.strip())
    assert install.returncode == (0 if arm == "full" else 2)
    assert (Path.home() / ".codex/config.toml").exists() == (arm == "full")
    if arm != "full":
        assert f"{67 - len(binaries)} supported tree-sitter grammars are missing" in install.stderr

    projects = {
        "cs": ("cs",),
        "ts": ("ts",),
        "tsx": ("tsx",),
        "mixed": MIXED,
        "cold-doctor": MIXED,
        "live": ("cs",),
    }
    try:
        params = StdioServerParameters(
            command="synapse", args=["serve"], env=dict(os.environ), cwd=Path.cwd()
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            assert {t.name for t in (await client.list_tools()).tools} == {
                "synapse_orient",
                "synapse_inspect",
            }
            for folder, extensions in projects.items():
                root = Path.cwd() / folder
                root.mkdir()
                for ext in extensions:
                    (root / f"demo.{ext}").write_text(FILES[ext])
                if folder == "live":
                    assert set(downloaded_languages()) == installed
                    await addition(client, root, inputs, cache)
                    break
                missing = {LANG[ext] for ext in extensions} - installed - {"csharp"}
                if folder == "cold-doctor":
                    doctor(root, missing)
                    continue
                if missing:
                    rejected(await call(client, root, terms=[extensions[0] + "Start"]), missing)
                    print("rejected", root.name, sorted(missing))
                else:
                    for ext in extensions:
                        await evidence(client, root, ext)
                doctor(root, missing)
        assert set(downloaded_languages()) == installed | {"java"}
    finally:
        for folder in projects:
            if Path(folder).exists():
                cli("watch", "stop", "--workspace", Path.cwd() / folder).check_returncode()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    asyncio.run(main(Path(sys.argv[1]), sys.argv[2].split("-")[0]))
