"""Exercise the installed Codex entry in a clean home with no optional toolchains."""

import asyncio
import json
import os
import shutil
import sys
import tomllib
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tree_sitter_language_pack import cache_dir

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.native93 import FILES, MIXED, cli, evidence


async def run() -> None:
    root = Path.cwd()
    home = root.parent / "home"
    assert sys.flags.isolated and Path.home() == home and root.name == "project"
    assert not list(root.iterdir()) and "SYNAPSE_TRUSTED_WORKSPACE" not in os.environ
    assert Path(sys.prefix).is_relative_to(home)
    tools = ("node", "go", "dotnet", "cargo", "rustc", "rust-analyzer", "tsc", "pyright")
    assert all(shutil.which(tool) is None for tool in tools)
    config = home / ".codex/config.toml"
    original = config.read_bytes()
    entry = tomllib.loads(original.decode())["mcp_servers"]["synapse"]
    assert entry == {"command": "synapse", "args": ["serve"]}
    assert shutil.which("synapse") == str(home / ".local/bin/synapse")
    assert "synapse_orient" in (home / ".codex/AGENTS.md").read_text()
    skill = home / ".codex/skills/synapse-code-context"
    assert (skill / "SKILL.md").is_file() and (skill / "references/evidence-semantics.md").is_file()
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(home)
    binaries = list(cache.glob("*.dylib"))
    print("parsers", len(binaries), sum(p.stat().st_size for p in binaries))
    for ext in MIXED:
        (root / f"demo.{ext}").write_text(FILES[ext])
    files = set(root.iterdir())
    params = StdioServerParameters(**entry, env=dict(os.environ), cwd=root)
    try:
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            instructions = (await client.initialize()).instructions or ""
            assert "verified-backend-calls" not in instructions
            assert {t.name for t in (await client.list_tools()).tools} == {
                "synapse_orient",
                "synapse_inspect",
            }
            reply = await client.call_tool("synapse_orient", {"terms": ["pyStart", "pyLeaf"]})
            assert not reply.isError
            for ext in MIXED:
                await evidence(client, root, ext)
        for args, warnings in (
            ((), set[str]()),
            (("--agent", "codex"), {"mcp_config", "instructions"}),
            (("--agent", "codex", "--scope", "user"), set[str]()),
        ):
            result = cli("doctor", *args, "--json")
            result.check_returncode()
            checks = {c["name"]: c for c in json.loads(result.stdout)["checks"]}
            assert {k for k, c in checks.items() if c["status"] != "ok"} == warnings, checks
            for key in sorted(warnings):
                assert checks[key]["status"] == "warn" and str(root) in checks[key]["message"]
            if "user" in args:
                assert str(config) in checks["mcp_config"]["message"]
                assert checks["instructions"]["message"] == (
                    f"Global instructions current at {config.parent / 'AGENTS.md'}"
                )
            print("doctor", args, [checks[key]["message"] for key in sorted(warnings)])
        empty = root.parent / "config-only"
        empty.mkdir()
        (empty / "config.toml").write_bytes(original)
        with patch.dict(os.environ, CODEX_HOME=str(empty)):
            result = cli("doctor", "--agent", "codex", "--scope", "user", "--json")
        result.check_returncode()
        checks = {c["name"]: c for c in json.loads(result.stdout)["checks"]}
        assert checks["mcp_config"]["status"] == "ok"
        assert checks["instructions"]["status"] == "warn"
        assert (
            checks["instructions"]["message"]
            == f"Global instructions absent at {empty / 'AGENTS.md'}"
        )
        assert not (empty / "AGENTS.md").exists()
        print("config-only", checks["instructions"]["message"])
        assert config.read_bytes() == original and set(root.iterdir()) == files
        print("complete", len(files), "files, no project additions")
    finally:
        cli("watch", "stop", "--workspace", root).check_returncode()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    asyncio.run(run())
