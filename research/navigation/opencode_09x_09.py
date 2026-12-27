"""Replay OpenCode delivery over loopback with scripted responses and no model inference."""

import argparse
import base64
import errno
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[2]
SKILL = "synapse-code-context"
TOKEN = "loopback-smoke-fixture"
TERM = "IdentifyRoot"


class FixtureResponses(BaseHTTPRequestHandler):
    """Translate deterministic fixture steps into OpenAI-compatible SSE chunks."""

    namespace = "synapse"

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_POST(self) -> None:
        assert self.path == "/v1/chat/completions", self.path
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        tools = [tool["function"]["name"] for tool in request.get("tools", [])]
        replies = [
            message["content"] for message in request["messages"] if message["role"] == "tool"
        ]
        response: dict[str, Any] = {"content": "Fixture complete"}
        reason = "stop"
        if "execute" in tools and len(replies) < 2:
            handle = re.search(r"s_[A-Za-z0-9_-]{22}", json.dumps(replies))
            if not replies or handle:
                operation = "inspect" if handle else "orient"
                arguments = (
                    {"symbols": [handle[0]], "focus": "source"} if handle else {"terms": [TERM]}
                )
                tool = f"tools.{self.namespace}.synapse_{operation}"
                code = f"return await {tool}({json.dumps(arguments)});"
                response = {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": f"call_{operation}",
                            "type": "function",
                            "function": {
                                "name": "execute",
                                "arguments": json.dumps({"code": code}),
                            },
                        }
                    ]
                }
                reason = "tool_calls"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for delta, finish in [({"role": "assistant", **response}, None), ({}, reason)]:
            chunk = {
                "id": "fixture",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "fixture",
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            }
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


class Replay:
    plugin_id = "synapse.smoke"

    def __init__(self, path: Path, binary: str, provider_port: int) -> None:
        self.path = path
        self.config = path / "config/opencode/opencode.json"
        self.config.parent.mkdir(parents=True, exist_ok=False)
        self.plugin = self.config.parent / "plugins/synapse-smoke.js"
        self.skill = path / "native-skill/SKILL.md"
        self.env = {
            "HOME": str(path / "home"),
            **{
                f"XDG_{key.upper()}_HOME": str(path / key)
                for key in ("config", "cache", "data", "state")
            },
            "PATH": f"{Path(sys.executable).absolute().parent}:/usr/bin:/bin",
            "TMPDIR": str(path / "tmp"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "OPENCODE_DISABLE_CLAUDE_CODE": "1",
            "OPENCODE_DISABLE_EXTERNAL_SKILLS": "1",
            "OPENCODE_DISABLE_MODELS_FETCH": "true",
            "OPENCODE_SERVER_PASSWORD": TOKEN,
            "SYNAPSE_DATA_DIR": str(path / "synapse"),
            "SYNAPSE_SMOKE_SKILL": str(self.skill),
            "SYNAPSE_SHARED_WATCH": "0",
            "FIXTURE_KEY": TOKEN,
        }
        for key in ("HOME", "TMPDIR"):
            Path(self.env[key]).mkdir()
        real_home = Path.home()
        blocked = [
            str(real_home / child)
            for child in (
                ".opencode",
                ".config",
                ".agents",
                ".claude",
                ".codex",
                ".local/share/opencode",
            )
        ]
        blocked += [
            "/Library/Application Support/opencode",
            str(ROOT / ".agents"),
            str(ROOT / "AGENTS.md"),
        ]
        rules = [
            "(version 1)",
            "(allow default)",
            "(deny network-outbound)",
            '(allow network-outbound (remote ip "localhost:*"))',
            "(deny file-write*)",
            f'(allow file-write* (subpath {json.dumps(str(path))}) (literal "/dev/null"))',
            *(f"(deny file-read* (subpath {json.dumps(item)}))" for item in blocked),
            f"(allow file-read* (literal {json.dumps(binary)}))",
        ]
        self.sandbox = ["/usr/bin/sandbox-exec", "-p", "\n".join(rules)]
        self.binary = binary
        self.url = ""
        self.config.write_text(
            json.dumps(
                {
                    "update": "disable",
                    "providers": {
                        "fixture": {
                            "name": "Fixture",
                            "env": ["FIXTURE_KEY"],
                            "package": "@opencode/ai/providers/openai-compatible",
                            "settings": {"baseURL": f"http://127.0.0.1:{provider_port}/v1"},
                            "models": {
                                "fixture": {"name": "Fixture", "capabilities": {"tools": True}}
                            },
                        }
                    },
                }
            )
        )

    def run(self, cwd: Path, *command: str) -> str:
        result = subprocess.run(
            [*self.sandbox, *command],
            cwd=cwd,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert result.returncode == 0, (command, result.returncode, result.stdout, result.stderr)
        return result.stdout

    def api(self, route: str, directory: Path | None = None, method: str = "GET") -> Any:
        query = urllib.parse.urlencode({"location[directory]": str(directory)}) if directory else ""
        auth = base64.b64encode(f"opencode:{TOKEN}".encode()).decode()
        request = urllib.request.Request(
            f"{self.url}{route}?{query}",
            method=method,
            headers={"Authorization": f"Basic {auth}"},
        )
        with urllib.request.urlopen(request, timeout=15) as result:
            return json.load(result) if result.status == 200 else None

    @contextmanager
    def host(self, cwd: Path, label: str) -> Iterator[None]:
        log = self.path / f"{label}-host.log"
        with (
            log.open("wb") as stream,
            subprocess.Popen(
                [
                    *self.sandbox,
                    self.binary,
                    "serve",
                    "--hostname",
                    "127.0.0.1",
                    "--port",
                    "0",
                    "--print-logs",
                ],
                cwd=cwd,
                env=self.env,
                stdout=stream,
                stderr=subprocess.STDOUT,
            ) as process,
        ):
            try:
                for _ in range(120):
                    address = re.search(
                        r"server listening on (http://127\.0\.0\.1:\d+)", log.read_text()
                    )
                    if address:
                        self.url = address[1]
                        break
                    assert process.poll() is None, log.read_text()
                    time.sleep(0.1)
                else:
                    raise AssertionError(f"OpenCode did not start. See {log}")
                yield
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()

    def servers(self, directory: Path) -> list[dict[str, Any]]:
        return cast(list[dict[str, Any]], self.api("/api/mcp", directory)["data"])

    def ready(self, directory: Path, name: str = "synapse") -> None:
        for _ in range(100):
            servers = self.servers(directory)
            if any(
                row["name"] == name and row["status"]["status"] == "connected" for row in servers
            ):
                assert sum(row["name"] == name for row in servers) == 1, servers
                return
            time.sleep(0.1)
        raise AssertionError((directory, servers))

    def tool_states(
        self, directory: Path, label: str, namespace: str = "synapse"
    ) -> list[dict[str, Any]]:
        self.ready(directory, namespace)
        FixtureResponses.namespace = namespace
        transcript = self.run(
            directory,
            self.binary,
            "run",
            "--server",
            self.url,
            "--model",
            "fixture/fixture",
            "--format",
            "json",
            f"Scripted navigation fixture for {label}",
        )
        (self.path / f"{label}.jsonl").write_text(transcript)
        return [
            row["part"]["state"]
            for line in transcript.splitlines()
            if (row := json.loads(line))["type"] == "tool_use"
        ]

    def roundtrip(
        self, directory: Path, label: str, filename: str, value: int, namespace: str = "synapse"
    ) -> str:
        tools = self.tool_states(directory, label, namespace)
        assert len(tools) == 2, tools
        orient, inspect = [json.loads(tool["output"]) for tool in tools]
        [match], [symbol] = orient["matches"], inspect["symbols"]
        handle = cast(str, match["h"])
        assert match["n"] == TERM and handle == symbol["h"], tools
        assert orient["files"] == inspect["files"] == [filename], tools
        assert f"return {value};" in symbol["src"]["text"], tools
        assert handle in tools[1]["input"]["code"], tools
        assert orient["payload_complete"] and inspect["payload_complete"], tools
        print(f"{label} {filename} returned {value} via {handle}", flush=True)
        return handle

    def skills(self, directory: Path) -> list[dict[str, Any]]:
        return [row for row in self.api("/api/skill", directory)["data"] if row["id"] == SKILL]

    def check_skill(self, root: Path, revision: int) -> None:
        (skill,) = self.skills(root)
        assert f"Smoke plugin revision {revision}." in skill["content"]

    def plugin_state(self, directory: Path, active: bool) -> None:
        for _ in range(100):
            entries = self.api("/api/plugin", directory)["data"]
            matching = [entry for entry in entries if entry.get("id") == self.plugin_id]
            if active and any(entry["state"]["status"] == "active" for entry in matching):
                return
            if not active and not matching:
                return
            time.sleep(0.1)
        raise AssertionError((directory, active, matching))

    def fixture(self, path: Path, filename: str, value: int) -> None:
        (path / filename).write_text(
            "public static class TestSubject {\n"
            f"    public static int {TERM}() {{ return {value}; }}\n"
            "}\n"
        )
        self.run(path, "git", "add", filename)
        self.run(
            path,
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-qm",
            "Smoke fixture",
        )


def replay(run: Replay) -> None:
    from tree_sitter_language_pack import cache_dir

    probe = (
        "import socket; channel = socket.socket(); channel.settimeout(1); "
        "print(channel.connect_ex(('198.51.100.1', 443)))"
    )
    assert int(run.run(run.path, sys.executable, "-c", probe)) == errno.EPERM
    active_cache = cache_dir()
    isolated_cache = run.run(
        run.path,
        sys.executable,
        "-c",
        "from tree_sitter_language_pack import cache_dir; print(cache_dir())",
    ).strip()
    assert Path(isolated_cache).is_relative_to(run.path), isolated_cache
    shutil.copytree(active_cache, isolated_cache)
    roots = run.path / "roots"
    first, second, linked = (roots / name for name in ("first", "second", "linked"))
    for path in (first, second):
        path.mkdir(parents=True)
        run.run(path, "git", "init", "-q")
    run.fixture(first, "Alpha.cs", 42)
    run.fixture(second, "Beta.cs", 31)
    run.run(first, "git", "worktree", "add", "-q", "--detach", str(linked))
    run.run(linked, "git", "rm", "-q", "Alpha.cs")
    run.fixture(linked, "Linked.cs", 17)
    nested = linked / "nested"
    nested.mkdir()
    source = ROOT / "src/synapse/skills" / SKILL
    shutil.copytree(source, run.skill.parent)

    with run.host(first, "initial"):
        assert run.servers(first) == []
        assert run.skills(first) == []
        print(run.run(first, "synapse", "install", "opencode", "--offline"), end="")
        installed_config = run.config.read_bytes()
        direct = run.roundtrip(first, "direct-first", "Alpha.cs", 42)
        direct_second = run.roundtrip(second, "direct-second", "Beta.cs", 31)
        run.roundtrip(nested, "direct-worktree", "Linked.cs", 17)
        cli_skill = run.skills(first)
        assert len(cli_skill) == 1 and str(run.config.parent) in cli_skill[0]["path"], cli_skill

    with run.host(first, "direct-reconnect"):
        assert run.roundtrip(first, "direct-reconnect", "Alpha.cs", 42) == direct
        run.plugin.parent.mkdir()
        plugin_source = Path(__file__).with_suffix(".js").read_text()
        run.plugin.write_text(plugin_source)
        run.api("/api/location/reload", method="POST")
        run.plugin_state(first, active=True)
        assert run.roundtrip(first, "overlap", "Alpha.cs", 42) == direct
        assert run.config.read_bytes() == installed_config and run.skills(first) == cli_skill

        pinned = json.loads(installed_config)
        pinned["mcp"]["synapse"]["command"].extend(["--workspace", str(second)])
        run.config.write_text(json.dumps(pinned))
        custom = run.config.read_bytes()
        run.api("/api/location/reload", method="POST")
        assert run.roundtrip(first, "overlap-custom-root", "Beta.cs", 31) == direct_second
        assert run.config.read_bytes() == custom
        run.config.write_bytes(installed_config)
        run.run(first, "synapse", "uninstall", "opencode", "--global")
        run.api("/api/location/reload", method="POST")
        assert run.roundtrip(first, "native-first", "Alpha.cs", 42) == direct
        run.roundtrip(second, "native-second", "Beta.cs", 31)
        run.roundtrip(nested, "native-worktree", "Linked.cs", 17)
        skills = run.skills(first)
        assert len(skills) == 1 and skills[0]["path"] == str(run.skill), skills
        assert "Smoke plugin revision 1" in skills[0]["content"], skills

    with run.host(first, "native-reconnect"):
        assert run.roundtrip(first, "native-reconnect", "Alpha.cs", 42) == direct
        assert "Smoke plugin revision 1" in run.skills(first)[0]["content"]

    run.plugin.write_text(plugin_source.replace("revision = 1", "revision = 2"))
    with run.host(first, "native-upgrade"):
        assert run.roundtrip(first, "native-upgrade", "Alpha.cs", 42) == direct
        assert "Smoke plugin revision 2" in run.skills(first)[0]["content"]
        run.run(first, "synapse", "install", "opencode", "--offline")
        restored_config = run.config.read_bytes()
        run.plugin.unlink()
        run.api("/api/location/reload", method="POST")
        assert run.roundtrip(first, "direct-after-plugin-removal", "Alpha.cs", 42) == direct
        assert run.config.read_bytes() == restored_config
        assert run.skills(first) == cli_skill
        run.plugin_state(first, active=False)
        run.run(first, "synapse", "uninstall", "opencode", "--global")
        run.api("/api/location/reload", method="POST")
        assert run.servers(first) == [] and run.skills(first) == []
        assert "fixture" in json.loads(run.config.read_text())["providers"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="fresh output directory under this checkout's .ai"
    )
    parser.add_argument("--opencode", default="opencode")
    args = parser.parse_args()
    path = args.directory.resolve()
    assert sys.platform == "darwin" and path.is_relative_to(ROOT / ".ai"), path
    path.mkdir(parents=True, exist_ok=False)
    binary = shutil.which(args.opencode)
    assert binary and Path(binary).is_absolute(), args.opencode
    with ThreadingHTTPServer(("127.0.0.1", 0), FixtureResponses) as provider:
        thread = threading.Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        run = Replay(path, binary, provider.server_port)
        try:
            print(run.run(path, binary, "--version"), end="")
            replay(run)
            print("Passed discovery, workspace, skill, overlap, reconnect, upgrade, and removal.")
        finally:
            provider.shutdown()
            thread.join()
            for directory in (path / "roots").glob("*"):
                with suppress(AssertionError):
                    run.run(path, "synapse", "watch", "stop", "--workspace", str(directory))


if __name__ == "__main__":
    main()
