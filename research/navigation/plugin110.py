"""Exercise the platform plugin launcher against a local wheel and the 0.8.0 baseline."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from threading import Timer
from typing import Any

from plugins.synapse.bootstrap import PLUGIN, minimum

BASELINE = "5328467f2f7d8c6bf334f9b213fdc1f7cccab58d2046aa4d5e3786081c34a143"


TOOLS = ["synapse_inspect", "synapse_orient"]


def send(process: subprocess.Popen[str], **message: object) -> None:
    assert process.stdin
    print(json.dumps(message), file=process.stdin, flush=True)


def receive(process: subprocess.Popen[str], key: str, value: object) -> dict[str, Any]:
    assert process.stdout
    for line in process.stdout:
        message: dict[str, Any] = json.loads(line)
        if message.get(key) == value:
            return message
    raise RuntimeError(f"Client exited before {key}={value}")


def profile_env(home: Path) -> dict[str, str]:
    env = dict(HOME=str(home), USERPROFILE=str(home))
    if os.name == "nt":
        local = home / "AppData" / "Local"
        local.mkdir(parents=True, exist_ok=True)
        env.update(
            LOCALAPPDATA=str(local), TREE_SITTER_LANGUAGE_PACK_CACHE_DIR=str(local / "grammars")
        )
    return env


def build(work: Path) -> Path:
    source = work / "source"
    source.mkdir()
    for name in (
        "pyproject.toml",
        "README.md",
        "LICENSE",
        "backends/java/SynapseJavac.java",
        "backends/typescript/calls.cjs",
        "backends/kotlin/build.sh",
        "backends/kotlin/SynapseKotlin.kt",
        "backends/kotlin/KotlinDeclarations.java",
    ):
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PLUGIN.parents[1] / name, source / name)
    shutil.copytree(
        PLUGIN.parents[1] / "src/synapse",
        source / "src/synapse",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    subprocess.run(["uv", "version", "--frozen", minimum()], cwd=source, check=True)
    subprocess.run(["uv", "build", "--wheel"], cwd=source, check=True)
    (wheel,) = (source / "dist").glob("*.whl")
    return wheel


def launch(bundle: Path, cwd: Path, env: dict[str, str]) -> None:
    command = bundle / ("launch.cmd" if os.name == "nt" else "launch")
    init = dict(
        protocolVersion="2025-06-18", capabilities={}, clientInfo=dict(name="ci", version="1")
    )
    with subprocess.Popen(
        [str(command)],
        cwd=cwd,
        env=env,
        text=True,
        encoding="utf-8",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as process:
        deadline = Timer(270, process.kill)
        deadline.start()
        try:
            send(process, jsonrpc="2.0", id=1, method="initialize", params=init)
            server = receive(process, "id", 1)["result"]["serverInfo"]
            assert server["name"] == "synapse"
            send(process, jsonrpc="2.0", method="notifications/initialized")
            send(process, jsonrpc="2.0", id=2, method="tools/list")
            tools = receive(process, "id", 2)["result"]["tools"]
            assert sorted(t["name"] for t in tools) == TOOLS
            assert process.stdin
            process.stdin.close()
            assert process.wait() == 0
        finally:
            deadline.cancel()
            if process.poll() is None:
                process.kill()


def smoke(work: Path) -> None:
    wheel = build(work)
    bundle = shutil.copytree(PLUGIN, work / "plugin cache")
    project = work / "project"
    project.mkdir()
    home = work / "profile"
    home.mkdir(exist_ok=True)
    env = dict(os.environ, **profile_env(home))
    env["UV_PYTHON_INSTALL_DIR"] = subprocess.check_output(
        ["uv", "python", "dir"], text=True
    ).strip()
    runtimes = home / ".local/share/synapse/plugin-runtimes"
    pin = bundle / "requirements.txt"
    pin.write_text(f"locker-room-tools-synapse-mcp==0.8.0 --hash=sha256:{BASELINE}\n")
    launch(bundle, project, env)
    assert (runtimes / "0.8.0/sha256").is_file()

    # A development checkout can still carry the previous release version.
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    pin.write_text(f"locker-room-tools-synapse-mcp=={minimum()} --hash=sha256:{digest}\n")
    constraint = work / "candidate.txt"
    constraint.write_text(f"locker-room-tools-synapse-mcp @ {wheel.as_uri()}\n")
    env["UV_CONSTRAINT"] = str(constraint)
    launch(bundle, bundle, env)
    receipt = runtimes / minimum() / "sha256"
    assert receipt.is_file()

    runtimes.rename(work / "upgraded")
    launch(bundle, bundle, env)
    stamp = receipt.stat().st_mtime_ns

    env.pop("UV_CONSTRAINT")
    env.pop("UV_FIND_LINKS", None)
    env.update(UV_OFFLINE="1", UV_NO_INDEX="1", UV_CACHE_DIR=str(work / "empty"))
    launch(bundle, project, env)
    assert receipt.stat().st_mtime_ns == stamp


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        smoke(Path(tmp).resolve())
