"""Replay OpenCode delivery over loopback with scripted responses and no model inference."""

import base64
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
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
