"""Offline controls for the explicitly managed OpenCode engine."""

import base64
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from research.navigation import oc_06
from research.navigation.oc_03 import FILES, SOURCE
from research.navigation.opencode_09x_09 import Replay

# Previous marketplace pin from e8b4978.
PREVIOUS = (
    "locker-room-tools-synapse-mcp==0.9.0 --hash=sha256:"
    "6f976cb704c0a5ad9f6623fb6c4d763f8b0c00129e86fd25c04f52c2b60900e9\n"
)


def preview(run: Replay, archive: Path, cold: bool) -> None:
    with tarfile.open(archive) as tar:
        tar.extractall(run.path / "preview", filter="data")
    stage = run.path / "preview/package"
    spec = stage / "package.json"
    manifest = json.loads(spec.read_bytes())
    private = "private" in manifest
    if private:
        assert manifest.pop("private") is True
        spec.write_text(json.dumps(manifest))
    assert manifest["repository"]["directory"] == "plugins/opencode"
    assert not manifest.get("scripts") and not manifest.get("dependencies")
    (report,) = json.loads(
        run.run(
            stage,
            "npm",
            "pack",
            "--dry-run",
            "--json",
            "--offline",
            "--ignore-scripts",
            "--no-update-notifier",
        )
    )
    assert report["version"] == manifest["version"]
    assert sorted(row["path"] for row in report["files"]) == sorted(FILES)
    if cold:
        dry_run = run.run(
            stage,
            "npm",
            "publish",
            *([] if private else [run.env["archive"]]),
            "--dry-run",
            "--offline",
            "--ignore-scripts",
            "--no-update-notifier",
            "--registry=http://127.0.0.1:1",
            "--json",
        )
        (run.path / "publish-dry-run.log").write_text(dry_run)
        published = json.loads(dry_run)[manifest["name"]]
        if not private:
            digest = hashlib.sha512(archive.read_bytes()).digest()
            assert published["integrity"] == "sha512-" + base64.b64encode(digest).decode()
        assert published["id"] == report["id"] and published["files"] == report["files"]
    assert not list(stage.glob("*.tgz"))

    print("Public manifest dry run:", report["id"], flush=True)


def setup(run: Replay, root: Path, cold: bool) -> Path:
    checkout = subprocess.run(
        [sys.executable, "-IBS", str(SOURCE / "engine.py"), "install", "--offline"],
        env=run.env,
        capture_output=True,
    )
    assert checkout.returncode and b"installed package" in checkout.stderr
    package = run.config.parent / "synapse-local/node_modules/@locker-room-tools/synapse-opencode"
    script = package / "engine.py"
    pin = package / "requirements.txt"
    current = pin.read_bytes()
    assert current == FILES["requirements.txt"].read_bytes()
    parent = Path(run.env["HOME"]) / ".local/share/synapse/opencode"
    target = parent / hashlib.sha256(current).hexdigest()
    assert not parent.exists()
    tools = run.path / "tools"
    tools.mkdir()
    (tools / "python3").symlink_to(Path(sys.executable).resolve())
    run.env["PATH"] = f"{tools}:{run.env['PATH']}"
    command = ["python3", "-IBS", str(script)]
    install = [*command, "install", "--offline"]

    def reject(expected: str, *args: str) -> None:
        result = subprocess.run(
            [*run.sandbox, *(args or install)],
            env=run.env,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode and expected.lower() in result.stderr.lower(), result

    reject("required", *command, "install")
    reject("Install uv")
    uv = shutil.which("uv")
    assert uv
    (tools / "uv").symlink_to(uv)
    cache = run.path / "uv"
    run.env["UV_CACHE_DIR"] = str(cache)
    reject("was not found in the cache")
    assert not target.exists()
    if cold:
        oc_06.cold_install(run, root, command, pin)
    else:
        cache_root = Path(subprocess.check_output([uv, "cache", "dir"], text=True).strip())
        for part in cache_root.glob("archive-v*"):
            (cache / part.name).symlink_to(part)
        for pattern in ("simple-v*", "wheels-v*"):
            for part in cache_root.glob(pattern):
                shutil.copytree(part, cache / part.name, symlinks=True, dirs_exist_ok=True)
    pin.write_text("https://example.invalid/engine.whl")
    reject("Invalid Synapse plugin release pin")
    pin.write_bytes(current.split(b"sha256:")[0] + b"sha256:" + b"0" * 64)
    run.env["UV_NO_VERIFY_HASHES"] = "1"
    reject("Computed:")
    assert not list(parent.iterdir())
    pin.write_bytes(current)
    print(run.run(root, *install), flush=True)
    receipt = target / "sha256"
    stamp = receipt.stat().st_mtime_ns
    (tools / "uv").unlink()
    run.run(root, *install)
    assert receipt.stat().st_mtime_ns == stamp
    with run.host(root, "managed-only"):
        run.plugin_state(root, active=True)
        run.roundtrip(root, "managed-only", "Alpha.cs", 42)
    marker = target / "venv/changed"
    marker.write_text("control")
    reject("Unverified")
    reject("Unverified", *command, "serve", "--workspace", str(root))
    reject("Unverified", *command, "remove")
    marker.unlink()
    pin.write_text(PREVIOUS)
    reject("Run explicit", *command, "serve", "--workspace", str(root))
    (tools / "uv").symlink_to(uv)
    run.env["UV_OFFLINE"] = "1"
    if cold:
        reject("0.9.0")
    else:
        assert "0.9.0 ready" in run.run(root, *command, "install", "--pypi")
        with run.host(root, "previous-engine"):
            run.plugin_state(root, active=True)
            run.roundtrip(root, "previous-engine", "Alpha.cs", 42)
        assert target.exists() and len(list(parent.iterdir())) == 2
        run.run(root, *command, "remove")
    pin.write_bytes(current)
    assert list(parent.iterdir()) == [target]
    run.run(root, *install)
    assert receipt.stat().st_mtime_ns == stamp
    return target
