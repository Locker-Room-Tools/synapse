"""Check a versioned wheel before and after a local uv tool upgrade."""

import asyncio
import hashlib
import json
import os
import sys
import tomllib
from pathlib import Path
from zipfile import ZipFile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.native93 import FILES, MIXED, call, cli, evidence


def agent_files(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file()
    }


def status() -> dict[str, object]:
    result = cli("status", "--json")
    result.check_returncode()
    page = json.loads(result.stdout)
    writer = page["daemon"]
    print(
        "runtime",
        page["runtime"]["package_version"],
        "watcher",
        writer["pid"],
        writer["writer_package_version"],
    )
    return dict(page)


async def run(phase: str) -> None:
    root = Path.cwd()
    host = root.parent
    assert sys.flags.isolated and root.name == "project" and Path.home() == host / "home"
    assert Path(sys.prefix).is_relative_to(Path.home())
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in os.environ
    version = "0.8.0" if phase == "before" else "0.9.0"
    (wheel,) = (host / "wheels").glob(f"locker_room_tools_synapse_mcp-{version}-*.whl")
    runtime = status()["runtime"]
    assert isinstance(runtime, dict) and runtime["package_version"] == version
    package = Path(runtime["package_location"])
    assert package.is_relative_to(Path(sys.prefix))
    with ZipFile(wheel) as archive:
        files = {n for n in archive.namelist() if n.startswith("synapse/")}
        assert all(archive.read(n) == (package.parent / n).read_bytes() for n in files)
        assert {n for n in files if n.endswith(".py")} == {
            str(p.relative_to(package.parent)) for p in package.rglob("*.py")
        }
        print("package", version, len(files))
    codex = Path.home() / ".codex"
    config = tomllib.loads((codex / "config.toml").read_text())
    assert config["model"] == "local-test" and (codex / "AGENTS.md").read_text().startswith(
        "# Existing global notes"
    )
    entry = config["mcp_servers"]["synapse"]
    assert entry == {"command": "synapse", "args": ["serve"]}
    record = host / "agent.json"
    if phase != "after":
        assert not list(root.iterdir())
        for ext in MIXED:
            (root / f"demo.{ext}").write_text(FILES[ext])
        with (codex / "AGENTS.md").open("a") as out:
            out.write("\n## Personal notes\nKeep this.\n")
        (codex / "skills/synapse-code-context/personal.txt").write_text("Keep this.\n")
        record.write_text(json.dumps(agent_files(codex), sort_keys=True))
    saved = json.loads(record.read_text())
    assert agent_files(codex) == saved
    params = StdioServerParameters(**entry, env=dict(os.environ), cwd=root)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        assert "verified-backend-calls" not in ((await client.initialize()).instructions or "")
        assert {t.name for t in (await client.list_tools()).tools} == {
            "synapse_orient",
            "synapse_inspect",
        }
        pairs = {ext: await evidence(client, root, ext) for ext in MIXED}
        if phase != "before":
            source = root / "demo.py"
            source.write_text(FILES["py"].replace("return pyLeaf()", "return pyLeaf() + 1"))
            async with asyncio.timeout(30):
                while True:
                    page = await call(client, root, symbols=pairs["py"][:1], focus="source")
                    item = page["symbols"][0]
                    if "pyLeaf() + 1" in item.get("src", {}).get("text", ""):
                        break
                    assert item.get("src_stale") and "src" not in item, item
                    await asyncio.sleep(0.25)
            assert await evidence(client, root, "py") == pairs["py"]
    (host / f"{phase}.json").write_text(json.dumps(pairs, sort_keys=True))
    if phase != "before":
        check = cli("doctor", "--agent", "codex", "--scope", "user", "--json")
        check.check_returncode()
        rows = json.loads(check.stdout)["checks"]
        assert len(rows) == 11 and all(c["status"] == "ok" for c in rows), rows
        print("doctor", len(rows), "ok")
        cli("install", "codex", "--offline").check_returncode()
    assert agent_files(codex) == saved
    assert {p.name for p in root.iterdir()} == {f"demo.{ext}" for ext in MIXED}
    daemon = status()["daemon"]
    assert isinstance(daemon, dict) and daemon["running"] and daemon["writer_contract_current"]
    print("complete", phase, len(saved), "agent files")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2 or sys.argv[1] not in ("before", "fresh", "after"):
        raise SystemExit("Enable assertions and supply before, fresh or after")
    asyncio.run(run(sys.argv[1]))
