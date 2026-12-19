"""Replay 0.9 cycle 4 in disposable homes. No solver, package install or user config."""

import asyncio
import json
import os
import subprocess
import sys
import tarfile
from collections import Counter
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import tiktoken
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from research.benchmarks.trial import wire
from synapse.cli import adapters as api
from synapse.mcp.instructions import SERVER_INSTRUCTIONS

TOKENS = tiktoken.get_encoding("o200k_base")
ROOT = Path(__file__).resolve().parents[2]


def seed(tag: str, temp: Path) -> None:
    """Only the old interpreter imports the historical adapter code."""
    archive = subprocess.check_output(["git", "archive", tag, "src"], cwd=ROOT)
    with tarfile.open(fileobj=BytesIO(archive)) as files:
        files.extractall(temp, filter="data")
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path("src").resolve()))
from synapse.cli import adapters as api
assert Path(api.__file__).resolve().is_relative_to(Path("src").resolve())
for name, adapter in api.ADAPTERS.items():
    if sys.argv[1] == "v0.5.0" and name != "codex":
        continue
    home = Path.cwd() / name
    os.environ["HOME"] = str(home)
    repo = home / "repo"
    repo.mkdir(parents=True)
    if adapter.global_instructions:
        api.install_global_instruction(name)
    if adapter.project_instructions:
        api.install_instruction_snippet(name, repo)
    if adapter.global_skill:
        api.install_global_skill(name)
    if adapter.project_skill:
        api.install_project_skill(name, repo)
""",
            tag,
        ],
        cwd=temp,
        env={"PATH": os.environ["PATH"], "HOME": str(temp)},
        check=True,
    )


def snapshot(home: Path) -> dict[Path, tuple[int, bytes]]:
    return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in home.rglob("*") if p.is_file()}


def preview(name: str, repo: Path, *, apply: bool = False) -> list[str]:
    adapter = api.ADAPTERS[name]
    states: list[str] = []
    for target, path in (
        (
            adapter.global_instructions,
            api.resolve_global_instruction_path(name) if adapter.global_instructions else None,
        ),
        (
            adapter.project_instructions,
            api.resolve_instruction_path(name, repo) if adapter.project_instructions else None,
        ),
    ):
        if target is None or path is None:
            states.append("-")
            continue
        assert path.is_relative_to(repo.parent)
        states.append(api.instruction_status(path, target))
        if target is adapter.global_instructions:
            api.install_global_instruction(name, dry_run=not apply)
        else:
            api.install_instruction_snippet(name, repo, dry_run=not apply)
    for location, path in (
        (
            adapter.global_skill,
            api.resolve_global_skill_path(name) if adapter.global_skill else None,
        ),
        (
            adapter.project_skill,
            api.resolve_project_skill_path(name, repo) if adapter.project_skill else None,
        ),
    ):
        if location is None or path is None:
            states.append("-")
            continue
        assert path.is_relative_to(repo.parent)
        status = api.install_skill(adapter, path, dry_run=not apply).status
        states.append({"unchanged": "current", "would-update": "stale", "updated": "stale"}[status])
    return states


def upgrades(temp: Path, tag: str) -> None:
    seed(tag, temp)
    counts: Counter[str] = Counter()
    for name in ["codex"] if tag == "v0.5.0" else api.ADAPTERS:
        home = temp / name
        repo = home / "repo"
        with patch.dict(os.environ, {"HOME": str(home)}, clear=True):
            before = snapshot(home)
            states = preview(name, repo)
            assert before == snapshot(home)
            assert states == preview(name, repo, apply=True)
            after = snapshot(home)
            assert all(state in ("-", "current") for state in preview(name, repo, apply=True))
            assert after == snapshot(home)
            print(tag, name, *states)
            counts.update(states)
    assert (
        counts
        == {
            "v0.5.0": {"stale": 3, "-": 1},
            "v0.7.0": {"stale": 58, "current": 16, "-": 14},
            "v0.8.0": {"current": 74, "-": 14},
        }[tag]
    )
    print(tag, dict(counts))


async def handshake(home: Path) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "synapse", "serve", "--workspace", str(home)],
        cwd=home,
        env={"HOME": str(home), "SYNAPSE_DATA_DIR": str(home / "data"), "_SYNAPSE_PROBE": "1"},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        assert (await session.initialize()).instructions == SERVER_INSTRUCTIONS
        tools = (await session.list_tools()).tools
        assert tools == (await session.list_tools()).tools
        assert {tool.name for tool in tools} == {"synapse_orient", "synapse_inspect"}
        schemas = [
            dict(name=t.name, description=t.description, inputSchema=t.inputSchema) for t in tools
        ]
        setup = wire(dict(instructions=SERVER_INSTRUCTIONS, tools=schemas))
        costs = len(TOKENS.encode(wire(schemas))), len(TOKENS.encode(setup))
        assert costs == (743, 1394)
        print("schemas, setup", *costs)


def codex(home: Path) -> None:
    repo = home / "repo"
    repo.mkdir(parents=True)
    (home / ".codex").mkdir()
    env = {"HOME": str(home), "CODEX_HOME": str(home / ".codex"), "PATH": os.environ["PATH"]}
    subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
    print(subprocess.check_output(["codex", "--version"], env=env, cwd=repo, text=True).strip())
    old = subprocess.check_output(
        ["git", "show", "v0.7.0:src/synapse/adapters/project-instructions-snippet.md"],
        cwd=ROOT,
        text=True,
    ).format(agent_id="codex")
    with patch.dict(os.environ, env, clear=True):
        project = api.resolve_instruction_path("codex", repo)
        global_path = api.resolve_global_instruction_path("codex")
        skill = api.resolve_global_skill_path("codex") / "SKILL.md"
        baseline = 0
        for case in (
            "configured",
            "project",
            "global",
            "both",
            "stale",
            "skill",
            "repeat",
            "mention",
        ):
            if case == "configured":
                (home / ".codex/config.toml").write_text(
                    f'[projects."{repo}"]\ntrust_level="trusted"\n[mcp_servers.synapse]\n'
                    f'command="{sys.executable}"\nargs=["-m","synapse","serve","--workspace","{repo}"]\n'
                    f'[mcp_servers.synapse.env]\n_SYNAPSE_PROBE="1"\nSYNAPSE_DATA_DIR="{home}/data"\n',
                    encoding="utf-8",
                )
            if case in ("project", "both", "skill"):
                api.install_instruction_snippet("codex", repo)
            if case == "global":
                project.unlink()
                api.install_global_instruction("codex")
            if case == "stale":
                project.write_text(old, encoding="utf-8")
            if case == "skill":
                api.install_global_skill("codex")
            prompt = "$synapse-code-context test" if case == "mention" else "test"
            raw = subprocess.check_output(
                ["codex", "debug", "prompt-input", prompt], cwd=repo, env=env, timeout=30
            )
            parts = [
                p["text"] for msg in json.loads(raw) for p in msg.get("content", []) if "text" in p
            ]
            text = "\n".join(parts)
            if case == "configured":
                print(
                    "MCP names, instructions in debug output",
                    raw.count(b"synapse_orient"),
                    raw.count(b"synapse_inspect"),
                    text.count(SERVER_INSTRUCTIONS.strip()),
                )
            for path in (global_path, project):
                if path.exists():
                    assert text.count(path.read_text(encoding="utf-8").strip()) == 1
            shown = [
                text.count(s.strip())
                for s in (api.global_snippet(), api.project_snippet("codex"), old)
            ]
            assert sum(shown) == int(project.exists()) + int(global_path.exists())
            index = text.count("synapse-code-context/SKILL.md")
            body = text.count("## Default workflow\n\nplan → orient → inspect")
            assert bool(index) == skill.exists() and body == 0
            cost = sum(
                len(TOKENS.encode(p.replace(str(home), "/fixture/home"))) for p in parts
            ) - len(TOKENS.encode(prompt))
            if case == "configured":
                baseline = cost
            print(case, *shown, index, body, cost - baseline)


def main() -> None:
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        for tag in ("v0.5.0", "v0.7.0", "v0.8.0"):
            upgrades(root / tag, tag)
        asyncio.run(handshake(root))
        codex(root / "client")


if __name__ == "__main__":
    main()
