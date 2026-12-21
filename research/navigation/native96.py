"""Compare doctor capability messages with installed C# path evidence."""

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation import native95 as replay
from research.navigation.native93 import cli


def doctor(root: Path, env: dict[str, str], expected: str) -> None:
    before = replay.snapshot(root.parent)
    args = ["synapse", "doctor", "--path", str(root)]
    data = subprocess.check_output([*args, "--json"], env=env, text=True, timeout=60)
    checks = json.loads(data)["checks"]
    assert all(c["status"] == "ok" for c in checks), checks
    (message,) = [c["message"] for c in checks if c["name"] == "server_instructions"]
    assert message == expected, message
    text = subprocess.check_output(args, env=env, text=True, timeout=60)
    assert f"[ok] server_instructions: {message}" in text.splitlines()
    assert "PointFact.cs" not in text + data
    assert replay.snapshot(root.parent) == before
    print("checks", [(c["name"], c["status"]) for c in checks])
    print("message", message)


async def case(root: Path, point: Path, state: str, candidate: bool) -> None:
    env = dict(os.environ)
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in env
    if state != "untrusted":
        env["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
    enabled = state in ("linked", "local")
    message = "Fresh server advertises structural navigation."
    if enabled:
        message = "Fresh server advertises structural navigation and verified call paths."
        if candidate:
            message += " No path tested."
    print("case", state)
    before = replay.snapshot(root.parent)
    params = StdioServerParameters(
        command="synapse", args=["serve", "--workspace", str(root)], env=env
    )
    try:
        doctor(root, env, message)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            instructions = (await client.initialize()).instructions or ""
            assert instructions and ("verified-backend-calls" in instructions) == enabled
            print("handshake", hashlib.sha256(instructions.encode()).hexdigest())
            assert {t.name for t in (await client.list_tools()).tools} == {
                "synapse_orient",
                "synapse_inspect",
            }
            names = await replay.endpoints(client, root, root, point)
            if state == "linked":
                await asyncio.sleep(5)
                await replay.withheld(client, root, names)
            elif state == "local":
                await replay.verified(client, root, names)
            else:
                await replay.structural(client, root, names)
        after = replay.snapshot(root.parent)
        added = sorted(after.keys() - before.keys())
        assert before.items() <= after.items()
        assert bool(added) == enabled and all(
            p.startswith("roslyn-project/obj/Debug/net11.0/") for p in added
        ), added
        print("writes", added)
        if enabled:
            doctor(root, env, message)
    finally:
        cli("watch", "stop", "--workspace", root).check_returncode()


async def run(inputs: Path, candidate: bool) -> None:
    root, point, ref, helper = replay.setup(inputs, False)
    replay.reference(ref, ref.parent / "roslyn/PointFact.cs", helper)
    await case(root, point, "linked", candidate)
    local = Path.cwd() / "control" / replay.DIR
    shutil.copytree(inputs / "synapse/backends", local.parent)
    point = replay.configure(local, True, probe=True)
    await case(local, point, "missing-restore", candidate)
    assert not (local / "obj/project.assets.json").exists()
    ref = Path.cwd() / "local-build" / replay.DIR
    shutil.copytree(local.parent, ref.parent)
    replay.restore(ref, inputs)
    replay.reference(ref, ref / point.name, helper)
    replay.restore(local, inputs)
    await case(local, point, "untrusted", candidate)
    await case(local, point, "local", candidate)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3 or sys.argv[2] not in ("before", "after"):
        raise SystemExit("Enable assertions and supply inputs and before or after")
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2] == "after"))
