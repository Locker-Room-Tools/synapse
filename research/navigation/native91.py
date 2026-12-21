"""Exercise an offline installation through its console script and public MCP surface."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent
from tree_sitter_language_pack import cache_dir

CASES = {
    "go": ("Start", "Leaf", "go/packages", "go1.26.2"),
    "rust": ("run", "choose", "rust-analyzer", "1.92.0 (ded5c06c 2025-12-08)"),
    "csharp": (
        "Start",
        "Leaf",
        "Roslyn",
        "Microsoft.CodeAnalysis.CSharp, Version=5.9.0.0, "
        "Culture=neutral, PublicKeyToken=31bf3856ad364e35",
    ),
    "typescript": ("render", "blue", "TypeScript", "6.0.3"),
    "python": ("Start", "Leaf", "Pyright", "1.1.414"),
}


def fixture(root: Path) -> None:
    root.mkdir(parents=True)
    if root.name == "go":
        (root / "go.mod").write_text("module example.local/probe\n\ngo 1.23\n")
        (root / "probe.go").write_text(
            "package probe\nfunc Leaf() int { return 11 }\nfunc Start() int { return Leaf() + 0 }\n"
        )
    elif root.name == "rust":
        (root / "Cargo.toml").write_text(
            '[package]\nname="probe"\nversion="0.1.0"\nedition="2021"\n'
        )
        (root / "src").mkdir()
        (root / "src/lib.rs").write_text(
            "pub fn run() -> u32 { choose() }\npub fn choose() -> u32 { 11 }\n"
        )
        subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=root, check=True)
    elif root.name == "csharp":
        (root / "Probe.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            "<TargetFramework>net11.0</TargetFramework></PropertyGroup></Project>"
        )
        (root / "Probe.cs").write_text(
            "using static Engine;\npublic class Probe {\n"
            " public static int Start() => Leaf() + 0;\n}\n"
        )
        (root / "Engine.cs").write_text(
            "public static class Engine { public static int Leaf() => 11; }\n"
        )
        subprocess.run(
            ["dotnet", "restore", "--source", root, "-p:NuGetAudit=false"], cwd=root, check=True
        )
    elif root.name == "typescript":
        (root / "tsconfig.json").write_text(
            '{"compilerOptions":{"strict":true,"jsx":"react","jsxFactory":"h",'
            '"module":"commonjs","target":"es2022","types":[]},"files":["render.tsx","leaf.ts"]}'
        )
        (root / "render.tsx").write_text(
            'import { blue } from "./leaf"\n'
            "declare global { namespace JSX { interface IntrinsicElements { div: {} } } }\n"
            "function h(tag: unknown, props: unknown, val?: number) { return val }\n"
            "export function render() { return <div>{blue()}</div> }\n"
        )
        (root / "leaf.ts").write_text("export function blue() { return 11 }\n")
    else:
        version = f"{sys.version_info.major}.{sys.version_info.minor}"
        (root / "pyrightconfig.json").write_text(json.dumps({"pythonVersion": version}))
        (root / "probe.py").write_text(
            "def Leaf() -> int: return 11\n\ndef Start() -> int: return Leaf() + 0\n"
        )


async def call(client: ClientSession, **args: object) -> dict[str, Any]:
    tool = "synapse_orient" if "terms" in args else "synapse_inspect"
    reply = await client.call_tool(tool, args)
    (content,) = reply.content
    assert not reply.isError and isinstance(content, TextContent), reply
    return dict(json.loads(content.text))


async def check(root: Path, *, grant: bool, installed: bool, sdk: str | None = None) -> list[str]:
    caller, target, provider, version = CASES[root.name]
    enabled = grant and installed
    gap = enabled and root.name == "go" and sdk is None
    env = dict(os.environ)
    if grant:
        env["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
    if sdk:
        env["GOROOT"] = sdk
    print(root.name, "installed", installed, "grant", grant, "GOROOT", sdk)
    params = StdioServerParameters(command="synapse", args=["serve"], env=env, cwd=root)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        instructions = (await client.initialize()).instructions or ""
        assert ("verified-backend-calls" in instructions) == enabled, instructions
        assert {t.name for t in (await client.list_tools()).tools} == {
            "synapse_orient",
            "synapse_inspect",
        }
        page = await call(client, terms=[caller, target])
        matches = {}
        for row in page["matches"]:
            item = (
                row if isinstance(row, dict) else dict(zip(page["match_fields"], row, strict=False))
            )
            matches[item["n"]] = item["h"]
        keys = [matches[caller], matches[target]]
        source = await call(client, symbols=keys[:1], focus="source")
        assert target + "()" in source["symbols"][0]["src"]["text"], source
        scope = "verified-backend-calls" if enabled else "indexed-exact-scoped-calls"
        async with asyncio.timeout(60):
            samples = 0
            while True:
                page = await call(client, symbols=keys, mode="path", focus="source")
                coverage = page["coverage"]
                assert coverage["scope"] == scope, page
                samples += 1
                if not enabled:
                    assert "generation" not in coverage and "provider" not in coverage
                    expected = "not-found" if root.name in ("typescript", "csharp") else "found"
                    assert page["status"] == expected, page
                    break
                if gap or page["status"] in ("unavailable", "stale"):
                    assert not {"src", "nodes", "hops"}.intersection(page), page
                    if gap:
                        assert page["status"] == "unavailable" and "generation" not in coverage, (
                            page
                        )
                        if samples == 6:
                            break
                    await asyncio.sleep(0.2)
                    continue
                assert page["status"] == "found" and [n["h"] for n in page["nodes"]] == keys, page
                (hop,) = page["hops"]
                assert hop["res"] == "backend" and target + "()" in json.dumps(page["src"])
                assert coverage["provider"] == provider and coverage["generation"]
                assert coverage["version"] == version, coverage
                break
        print(scope, page["status"], samples, coverage.get("provider"), coverage.get("version"))
    checks = json.loads(
        subprocess.check_output(
            ["synapse", "doctor", "--path", root, "--json"], env=env, cwd=root.parent, timeout=60
        )
    )["checks"]
    assert all(c["status"] == "ok" for c in checks), checks
    (message,) = [c["message"] for c in checks if c["name"] == "server_instructions"]
    assert "structural navigation" in message and ("verified call paths" in message) == enabled, (
        message
    )
    print(message)
    return keys


async def main(inputs: Path) -> None:
    assert sys.flags.isolated and Path(sys.prefix) == Path.cwd() / "venv"
    assert shutil.which("synapse") == str(Path(sys.prefix) / "bin/synapse")
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in os.environ and "GOROOT" not in os.environ
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(Path.cwd() / "home")
    install = ["synapse", "install", "codex", "--offline"]
    result = subprocess.run(install, capture_output=True, text=True)
    assert result.returncode == 2 and "grammars are missing" in result.stderr, result
    config = Path.home() / ".codex/config.toml"
    assert not config.exists()
    print(result.stderr.strip())
    shutil.copytree(inputs / "grammars", cache, dirs_exist_ok=True)
    subprocess.run(install, check=True)
    entry = tomllib.loads(config.read_text())["mcp_servers"]["synapse"]
    assert entry == {"command": "synapse", "args": ["serve"]}, entry
    sdk = subprocess.check_output(["go", "env", "GOROOT"], text=True).strip()
    roots = [Path.cwd() / "projects" / name for name in CASES]
    data = Path(os.environ["SYNAPSE_DATA_DIR"])
    assert data == Path.cwd() / "data" and not (data / "managed").exists()
    baseline: dict[Path, list[str]] = {}
    try:
        for root in roots:
            fixture(root)
            baseline[root] = await check(root, grant=False, installed=False)
            assert await check(root, grant=True, installed=False) == baseline[root]
        for root in roots:
            store = data / "managed" / root.name
            shutil.copytree(inputs / "tools" / root.name, store / "v1")
            (store / "active").write_bytes(b"v1")
            assert await check(root, grant=False, installed=True) == baseline[root]
            assert await check(root, grant=True, installed=True) == baseline[root]
            if root.name == "go":
                assert await check(root, grant=True, installed=True, sdk=sdk) == baseline[root]
    finally:
        for root in roots:
            if not root.is_dir():
                continue
            subprocess.run(["synapse", "watch", "stop", "--workspace", root], check=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    asyncio.run(main(Path(sys.argv[1])))
