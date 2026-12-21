"""Exercise the actual marketplace commands in disposable, unauthenticated CLI profiles."""

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from plugins.synapse.bootstrap import PLUGIN
from research.navigation.plugin110 import smoke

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


def codex(process: subprocess.Popen[str]) -> None:
    info = dict(name="plugin_test", title="Plugin check", version="1")
    send(process, method="initialize", id=0, params=dict(clientInfo=info))
    assert "result" in receive(process, "id", 0)
    send(process, method="initialized")
    send(process, method="mcpServerStatus/list", id=1, params=dict(serverName="synapse"))
    (server,) = receive(process, "id", 1)["result"]["data"]
    assert server["pluginId"] == "synapse@locker-room-tools"
    assert sorted(server["tools"]) == TOOLS, server


def claude(process: subprocess.Popen[str]) -> None:
    for i in range(121):
        op = "initialize" if i == 0 else "mcp_status"
        send(process, type="control_request", request_id=str(i), request=dict(subtype=op))
        reply = receive(process, "type", "control_response")["response"]
        assert reply["request_id"] == str(i) and reply["subtype"] == "success", reply
        if not i:
            continue
        servers = reply["response"]["mcpServers"]
        for server in servers:
            if server["name"] == "plugin:synapse:synapse" and server["status"] != "pending":
                assert server["status"] == "connected", server
                assert sorted(t["name"] for t in server["tools"]) == TOOLS
                return
        time.sleep(0.25)
    raise RuntimeError("Claude Code did not connect to the Synapse plugin")


def clients(work: Path) -> None:
    home = work / "profile"
    (home / ".codex").mkdir()
    (home / ".claude").mkdir()
    project = work / "project"
    market = work / "local marketplace"
    for folder in (".agents/plugins", ".claude-plugin"):
        shutil.copytree(PLUGIN.parents[1] / folder, market / folder)
    shutil.copytree(work / "plugin cache", market / "plugins/synapse")
    env = {
        k: os.environ[k]
        for k in ("PATH", "SystemRoot", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR")
        if k in os.environ
    }
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        CODEX_HOME=str(home / ".codex"),
        CLAUDE_CONFIG_DIR=str(home / ".claude"),
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
        DISABLE_AUTOUPDATER="1",
        ANTHROPIC_API_KEY="fixture",
        ANTHROPIC_BASE_URL="http://127.0.0.1:1",
    )
    for name in ("codex", "claude"):
        exe = shutil.which(name)
        assert exe, f"Missing {name} CLI"
        install = "add" if name == "codex" else "install"
        for args in (["marketplace", "add", str(market)], [install, "synapse@locker-room-tools"]):
            subprocess.run([exe, "plugin", *args], cwd=project, env=env, timeout=60, check=True)
        args = (
            ["app-server"]
            if name == "codex"
            else [
                "-p",
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
                "--verbose",
                "--no-session-persistence",
            ]
        )
        with subprocess.Popen(
            [exe, *args],
            cwd=project,
            env=env,
            text=True,
            encoding="utf-8",
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as process:
            try:
                (codex if name == "codex" else claude)(process)
            finally:
                assert process.stdin
                process.stdin.close()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
        print(f"{name} loaded both plugin tools")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        smoke(work)
        clients(work)
