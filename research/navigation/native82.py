"""Compare clean and upgraded offline Codex installs in disposable Go workspaces."""

import asyncio
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tomllib
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from tree_sitter_language_pack import cache_dir

from research.navigation.host60 import activate, inventory
from research.navigation.native24 import call, orient_handles
from research.navigation.native25 import save
from research.navigation.native26 import session
from research.navigation.native51 import visible
from research.navigation.native60 import verify_path
from research.navigation.native63 import fixture
from synapse.core.watch import read_watch_status, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import db_file_path, detect_workspace_root


def install(python: Path, folder: Path) -> None:
    (wheel,) = folder.glob("*.whl")
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--offline",
            "--python",
            python,
            "--reinstall-package",
            "locker-room-tools-synapse-mcp",
            wheel,
        ],
        check=True,
    )
    package = Path(
        subprocess.check_output(
            [python, "-I", "-c", "import synapse; print(synapse.__file__)"], text=True
        ).strip()
    ).parent
    assert package.is_relative_to(python.parent.parent)
    with ZipFile(wheel) as archive:
        modules = {n for n in archive.namelist() if n.startswith("synapse/") and n.endswith(".py")}
        assert modules == {str(p.relative_to(package.parent)) for p in package.rglob("*.py")}
        assert all(archive.read(n) == (package.parent / n).read_bytes() for n in modules)
    version = subprocess.check_output([python, "-I", "-m", "synapse", "--version"], text=True)
    print(
        "wheel",
        folder.name,
        version.strip(),
        len(modules),
        hashlib.sha256(wheel.read_bytes()).hexdigest(),
    )


def index_state(root: Path) -> tuple[int, str]:
    db = db_file_path(root)
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        (stamp,) = conn.execute("SELECT indexed_at FROM files WHERE path='probe.go'").fetchone()
    status = read_watch_status(root)
    assert status.running
    print("index", db.stat().st_ino, stamp, "watch", status.pid)
    return db.stat().st_ino, str(stamp)


async def probe(
    python: Path, root: Path, *, trusted: bool = False, enabled: bool = False
) -> list[str]:
    async with session(python, root, root if trusted else None, enabled) as client:
        ids = orient_handles(await call(client, None, terms=["Start", "Leaf"]))
        keys = [ids["Start", "probe.go", 3], ids["Leaf", "probe.go", 2]]
        if enabled:
            previous = await verify_path(client, keys, 3, "go/packages", "Leaf() + 0")
            source = root / "probe.go"
            save(source, source.read_text().replace("+ 0", "+ 1"))
            assert await verify_path(client, keys, 3, "go/packages", "Leaf() + 1") != previous
            print("verified path and edit", keys)
        else:
            await visible(client, keys[0], "Leaf() + 0")
            path = json.loads(await call(client, None, symbols=keys, mode="path"))
            print("structural", trusted, keys, path["status"], path["coverage"]["scope"])
            assert path["status"] == "found" and [n["h"] for n in path["nodes"]] == keys
            assert path["coverage"]["scope"] == "indexed-exact-scoped-calls"
        return keys


async def run(
    base: Path, wheels: Path, helper: Path, upgrade: bool, diagnostics: bool = False
) -> None:
    root, home, data = base / "go", base / "home", base / "data"
    codex = home / ".codex"
    python = base / "venv/bin/python"
    print("arm", base.name)
    subprocess.run(
        ["uv", "venv", "--offline", "--python", sys.executable, base / "venv"], check=True
    )
    install(python, wheels / ("release" if upgrade else "current"))
    fixture(root)
    assert detect_workspace_root(root) == root
    (root / ".git").mkdir()
    home.mkdir()
    original_cache = Path(cache_dir())
    env = dict(
        HOME=str(home),
        CODEX_HOME=str(codex),
        SYNAPSE_DATA_DIR=str(data),
        PATH=f"{python.parent}:{os.environ['PATH']}",
        GOTOOLCHAIN="local",
        GOWORK="off",
        GOPROXY="off",
        GOSUMDB="off",
        SYNAPSE_SHARED_WATCH="1",
        UV_CACHE_DIR=subprocess.check_output(["uv", "cache", "dir"], text=True).strip(),
    )

    def cli(command: str, expected: int = 0) -> str:
        args = [str(python.parent / "synapse"), command, "codex", "--offline"]
        if command == "setup":
            args.extend(["--path", str(root)])
        result = subprocess.run(args, cwd=root, text=True, capture_output=True, timeout=90)
        print(command, result.returncode, result.stderr.strip()[-220:])
        assert result.returncode == expected, (result.stdout, result.stderr)
        return result.stdout + result.stderr

    structural = "Fresh server advertises structural navigation."
    verified = (
        "Fresh server advertises structural navigation and verified call paths. No path tested."
    )

    def doctor(*, trusted: bool = True, expected: str = structural) -> bytes:
        args: list[str | Path] = [
            python,
            "-I",
            "-m",
            "synapse",
            "doctor",
            "--path",
            root,
            "--agent",
            "codex",
        ]
        environment = dict(os.environ)
        if trusted:
            environment["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
        output = subprocess.check_output([*args, "--json"], cwd=root, env=environment, timeout=90)
        checks = json.loads(output)["checks"]
        status = {check["name"]: check["status"] for check in checks}
        print("doctor", output.decode().strip())
        assert len(status) == 11 and all(value == "ok" for value in status.values())
        if diagnostics:
            assert {"name": "server_instructions", "status": "ok", "message": expected} in checks
            text = subprocess.check_output(args, cwd=root, env=environment, timeout=90, text=True)
            assert f"[ok] server_instructions: {expected}" in text
            print("navigation", trusted, expected)
        return output

    with patch.dict(os.environ, env, clear=True):
        target = Path(
            subprocess.check_output(
                [
                    python,
                    "-I",
                    "-c",
                    "from tree_sitter_language_pack import cache_dir; print(cache_dir())",
                ],
                text=True,
            ).strip()
        )
        assert target.is_relative_to(home)
        assert "grammars are missing" in cli("install", 2) and not codex.exists()
        shutil.copytree(original_cache, target, dirs_exist_ok=True)
        codex.mkdir()
        (root / ".codex").mkdir()
        configs = [codex / "config.toml", root / ".codex/config.toml"]
        guides = [codex / "AGENTS.md", root / "AGENTS.md"]
        skill = codex / "skills/synapse-code-context"
        for path in configs:
            path.write_text('model = "local"\n')
        for path in guides:
            path.write_text("# Local rules\n")

        def snapshot() -> dict[Path, bytes]:
            return {
                p: p.read_bytes() for p in [*configs, *guides, *skill.rglob("*")] if p.is_file()
            }

        try:
            cli("install")
            setup = cli("setup")
            if diagnostics:
                message = "server instructions advertised" if upgrade else structural
                assert f"[ok] server_instructions: {message}" in setup
            for path in configs:
                config = tomllib.loads(path.read_text())
                assert config["model"] == "local"
                server = config["mcp_servers"]["synapse"]
                if path == configs[0]:
                    assert server["command"] == "synapse" and server["args"] == ["serve"]
                else:
                    assert server["command"] == str(python)
                    assert server["args"] == ["-m", "synapse", "serve", "--workspace", str(root)]
            assert (skill / "SKILL.md").is_file() and (skill / ".synapse-managed.json").is_file()
            for path in guides:
                assert path.read_text().startswith("# Local rules\n")
                with path.open("a") as out:
                    out.write("\n## Local notes\nKeep this.\n")
            (skill / "local.md").write_text("Keep this.\n")
            before = snapshot()
            keys = await probe(python, root)
            state = index_state(root)
            if upgrade:
                install(python, wheels / "current")
                assert snapshot() == before
                assert await probe(python, root) == keys
                assert index_state(root) == state
            cli("install")
            setup = cli("setup")
            if diagnostics:
                assert f"[ok] server_instructions: {structural}" in setup
            assert snapshot() == before
            assert index_state(root) == state
            if upgrade:
                managed = skill / "SKILL.md"
                for path, command in (
                    (guides[0], "install"),
                    (guides[1], "setup"),
                    (managed, "install"),
                ):
                    path.write_bytes(
                        before[path].replace(b"Synapse", b"Customized Synapse", 1)
                        if path == managed
                        else before[path].replace(
                            b"\n## Local notes", b"\nPersonal note.\n\n## Local notes"
                        )
                    )
                    edited = snapshot()
                    assert edited != before and "modified" in cli(command, 2)
                    assert snapshot() == edited
                    path.write_bytes(before[path])

                # Matching historical bytes distinguish a managed update from a user edit.
                old = subprocess.check_output(
                    ["git", "show", "v0.7.0:src/synapse/adapters/project-instructions-snippet.md"]
                )
                current = (
                    Path("src/synapse/adapters/project-instructions-snippet.md")
                    .read_text()
                    .format(agent_id="codex")
                )
                guides[1].write_bytes(
                    before[guides[1]].replace(
                        current.strip().encode(), old.strip().replace(b"{agent_id}", b"codex")
                    )
                )
                managed.write_bytes(
                    subprocess.check_output(
                        ["git", "show", "v0.7.0:src/synapse/skills/synapse-code-context/SKILL.md"]
                    )
                )
                manifest = skill / ".synapse-managed.json"
                payload = json.loads(before[manifest])
                payload["files"]["SKILL.md"] = hashlib.sha256(managed.read_bytes()).hexdigest()
                manifest.write_text(json.dumps(payload))
                assert (
                    guides[1].read_bytes() != before[guides[1]]
                    and managed.read_bytes() != before[managed]
                )
                cli("install")
                assert (
                    managed.read_bytes() == before[managed]
                    and guides[1].read_bytes() != before[guides[1]]
                )
                cli("setup")
                assert snapshot() == before
                print("managed refresh and edit protection passed")
            assert await probe(python, root, trusted=True) == keys
            missing = doctor()
            slot = data / "managed/go/v1"
            slot.mkdir(parents=True)
            shutil.copy(helper, slot / "synapse-go")
            assert activate(slot, inventory(slot))
            assert await probe(python, root) == keys
            if diagnostics:
                doctor(trusted=False)
            print("identical doctor reports", doctor(expected=verified) == missing)
            assert await probe(python, root, trusted=True, enabled=True) == keys
            assert snapshot() == before
            print("integration unchanged after edit")
        finally:
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory(dir="/tmp") as tmp:
        for mode in ("clean", "upgrade"):
            asyncio.run(
                run(
                    Path(tmp).resolve() / mode,
                    Path(sys.argv[1]).resolve(),
                    Path(".ai/cycle33/go/go-evidence").resolve(),
                    mode == "upgrade",
                    diagnostics="--diagnostics" in sys.argv[2:],
                )
            )
