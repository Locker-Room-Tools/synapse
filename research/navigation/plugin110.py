"""Exercise the platform plugin launcher against a local wheel and the 0.8.0 baseline."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from plugins.synapse.bootstrap import PLUGIN, minimum

BASELINE = "5328467f2f7d8c6bf334f9b213fdc1f7cccab58d2046aa4d5e3786081c34a143"


def build(work: Path) -> Path:
    source = work / "source"
    source.mkdir()
    for name in ("pyproject.toml", "README.md", "LICENSE"):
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
    messages: list[dict[str, object]] = [
        dict(id=1, method="initialize", params=init),
        dict(method="notifications/initialized"),
        dict(id=2, method="tools/list"),
    ]
    reply = subprocess.run(
        [str(command)],
        cwd=cwd,
        env=env,
        input="".join(json.dumps(dict(jsonrpc="2.0", **msg)) + "\n" for msg in messages),
        text=True,
        stdout=subprocess.PIPE,
        timeout=270,
        check=True,
    )
    results = {m["id"]: m["result"] for m in map(json.loads, reply.stdout.splitlines())}
    assert results[1]["serverInfo"]["name"] == "synapse"
    assert sorted(t["name"] for t in results[2]["tools"]) == ["synapse_inspect", "synapse_orient"]


def smoke(work: Path) -> None:
    wheel = build(work)
    bundle = shutil.copytree(PLUGIN, work / "plugin cache")
    project = work / "project"
    project.mkdir()
    home = work / "profile"
    home.mkdir(exist_ok=True)
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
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
