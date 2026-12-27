"""Public release controls and explicit cold PyPI installation for OpenCode."""

import json
import runpy
import subprocess
import sys
from pathlib import Path

from research.navigation.oc_03 import FILES
from research.navigation.opencode_09x_09 import Replay


def ready(stdout: str) -> bool:
    version = runpy.run_path(str(FILES["bootstrap.py"]))["minimum"]()
    return stdout.startswith(f"Synapse {version} ready at ")


def reject_bad_packages(fixture: Path) -> None:
    source = fixture / "plugins/opencode"
    spec = source / "package.json"
    pin = fixture / "plugins/synapse/requirements.txt"
    original = pin.read_bytes()
    manifest = spec.read_bytes()
    dest = fixture / "rejected"

    def reject(message: str) -> None:
        result = subprocess.run(
            [sys.executable, str(source / "pack.py"), str(dest)], capture_output=True, text=True
        )
        assert result.returncode and message in result.stderr, result
        assert not list(dest.glob("*.tgz"))

    version = runpy.run_path(str(pin.with_name("bootstrap.py")))["minimum"]()
    assert not ready(f"Synapse 1{version} ready at /tmp/python")
    pin.write_bytes(original.split()[0])
    reject("Invalid Synapse plugin release pin")
    pin.write_bytes(original)
    data = json.loads(manifest)
    data["name"] = "synapse-opencode"
    spec.write_text(json.dumps(data))
    reject("Expected the Locker Room Tools npm package")
    data = json.loads(manifest)
    data["files"].remove("requirements.txt")
    spec.write_text(json.dumps(data))
    reject("Unexpected OpenCode package contents")
    spec.write_bytes(manifest)


def install_pypi(run: Replay, root: Path, command: list[str]) -> str:
    assert "UV_OFFLINE" not in run.env
    # Only the explicit install gets external HTTPS. Keep filesystem restrictions.
    rules = (
        run.sandbox[-1]
        + """
(allow network-outbound (literal "/private/var/run/mDNSResponder"))
(allow network-outbound (remote tcp "*:443"))
"""
    )
    result = subprocess.run(
        [*run.sandbox[:-1], rules, *command, "install", "--pypi"],
        cwd=root,
        env=run.env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    (run.path / "pypi.log").write_text(result.stderr)
    assert result.returncode == 0, result.stderr
    return result.stdout


def cold_install(run: Replay, root: Path, command: list[str], pin: Path) -> None:
    cache = run.path / "cold-uv"
    assert not cache.exists()
    run.env["UV_CACHE_DIR"] = str(cache)
    stdout = install_pypi(run, root, command)
    assert ready(stdout), stdout
    print(stdout, flush=True)
    with run.host(root, "cold-pypi"):
        run.plugin_state(root, active=True)
        run.roundtrip(root, "cold-pypi", "Alpha.cs", 42)
    run.run(root, *command, "remove")
    # Use the newly populated cache for a separate, ordinary CLI installation.
    uv = ("uv", "--offline", "--no-config", "--no-python-downloads")
    runtime = run.path / "runtime"
    run.run(root, *uv, "venv", "--no-project", "--python", "python3", str(runtime))
    run.run(
        root,
        *uv,
        "pip",
        "install",
        "--no-build",
        "--link-mode",
        "copy",
        "--python",
        str(runtime),
        "-r",
        str(pin),
    )
