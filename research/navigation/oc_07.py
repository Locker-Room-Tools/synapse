"""Verify private OpenCode archives in the isolated Linux CI container."""

import base64
import hashlib
import json
import os
import re
import socket
import subprocess
import tarfile
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from research.navigation import oc_04, oc_06
from research.navigation.oc_02 import check_servers
from research.navigation.oc_04 import Standalone
from research.navigation.opencode_09x_09 import FixtureResponses

ARCHIVE = "synapse-opencode-0.2.0.tgz"
# Published rollback pins from the corresponding release tags.
ROLLBACK = {
    "0.9.3": "66742f8c7a1b26dd55ed2c697e7404fc08e308fda02db880a3f972658a128ad1",
    "0.9.4": "73b701b01bce4a470e9712181635c7af4e96a3de784caabc3760d4507cc2e21a",
}


def previous_pin(version: str) -> bytes:
    return f"locker-room-tools-synapse-mcp=={version} --hash=sha256:{ROLLBACK[version]}\n".encode()


def stage(out: Path) -> None:
    private, _ = oc_04.release(out)
    oc_06.reject_bad_packages(out / "fixture")
    with tarfile.open(private) as tar:
        tar.extractall(out, filter="data")
    package = out / "package"
    manifest = json.loads((package / "package.json").read_bytes())
    assert manifest["private"] is True
    current = (package / "requirements.txt").read_bytes()
    for name in ROLLBACK:
        pin = previous_pin(name)
        assert pin != current
        (out / f"{name}.txt").write_bytes(pin)
        (package / "requirements.txt").write_bytes(pin)
        dest = out / name
        dest.mkdir()
        (report,) = json.loads(
            subprocess.check_output(
                [
                    "npm",
                    "pack",
                    "--offline",
                    "--ignore-scripts",
                    "--json",
                    "--pack-destination",
                    str(dest),
                ],
                cwd=package,
            )
        )
        data = (dest / ARCHIVE).read_bytes()
        sri = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
        assert report["integrity"] == sri
        with tarfile.open(dest / ARCHIVE) as packed, tarfile.open(private) as source:
            assert sorted(packed.getnames()) == sorted(source.getnames())
            for member in packed:
                stream = packed.extractfile(member)
                assert member.isfile() and stream
                assert stream.read() == (out / member.name).read_bytes()
        print(name, hashlib.sha256(data).hexdigest(), sri)


def check(run: Standalone, rollback: str | None) -> None:
    root = run.path / "root"
    root.mkdir()
    run.sandbox = []  # Docker provides isolation, including a loopback-only network.
    run.env["UV_CACHE_DIR"] = os.environ["UV_CACHE_DIR"]
    run.env["UV_OFFLINE"] = "1"
    original = run.config.read_bytes()
    print(run.run(root, run.binary, "--version"), flush=True)
    run.run(root, "git", "init", "-q")
    run.fixture(root, "Alpha.cs", 42)
    with tarfile.open(ARCHIVE) as tar:
        readme = tar.extractfile("package/README.md")
        assert readme
        install, remove, *_ = re.findall(r"```sh\n(.*?)```", readme.read().decode(), re.S)
    setup = install.split("mkdir -p", 1)[0]
    package = run.config.parent / "synapse-local/node_modules/synapse-opencode"
    command = ("python3", "-IBS", str(package / "engine.py"))
    parent = Path(run.env["HOME"]) / ".local/share/synapse/opencode"
    receipts: dict[Path, int] = {}
    handle = ""
    phases = ("initial", "upgrade", "rollback") if rollback else ("managed",)
    for phase in phases:
        old = phase in ("initial", "rollback")
        archive = Path(f"{rollback}.tgz") if old else Path(ARCHIVE)
        run.env["archive"] = str(archive.resolve())
        update = setup + 'install_synapse_archive "$archive"'
        run.run(root, "/bin/sh", "-ec", update if receipts else install)
        with tarfile.open(archive) as tar:
            for member in tar:
                stream = tar.extractfile(member)
                path = package / member.name.removeprefix("package/")
                assert stream and stream.read() == path.read_bytes(), member.name
        manifest = json.loads((package / "package.json").read_bytes())
        assert manifest["name"] == "synapse-opencode" and manifest["version"] == "0.2.0"
        assert manifest["license"] == "MIT"
        assert manifest["private"] is True
        assert manifest["repository"]["directory"] == "plugins/opencode"
        assert not manifest.get("scripts") and not manifest.get("dependencies")
        pin = (package / "requirements.txt").read_bytes()
        assert pin == (
            previous_pin(rollback) if old and rollback else Path("/opt/pin.txt").read_bytes()
        )
        target = parent / hashlib.sha256(pin).hexdigest()
        assert target.exists() == (phase == "rollback")
        result = run.run(root, *command, "install", "--offline")
        version = pin.decode().split("==")[1].split()[0]
        assert result.strip() == f"Synapse {version} ready at {target}/venv/bin/python"
        print(phase, result, flush=True)
        receipt = target / "sha256"
        receipts.setdefault(receipt, receipt.stat().st_mtime_ns)
        assert set(parent.iterdir()) == {p.parent for p in receipts}
        assert all(p.stat().st_mtime_ns == stamp for p, stamp in receipts.items())
        with run.host(root, phase):
            run.plugin_state(root, active=True)
            run.check_skill(root, 1)
            current = run.roundtrip(root, phase, "Alpha.cs", 42)
            assert not handle or current == handle
            handle = current
            assert len(run.servers(root)) == 1
        assert run.config.read_bytes() == original
    requirement = package / "requirements.txt"
    requirement.write_bytes(pin.split(b"sha256:")[0] + b"sha256:" + b"0" * 64)
    try:
        run.run(root, *command, "install", "--offline")
    except AssertionError as error:
        assert "Computed:" in str(error), error
    else:
        raise AssertionError("Corrupt wheel hash accepted")
    requirement.write_bytes(pin)
    assert set(parent.iterdir()) == {p.parent for p in receipts}
    marker = target / "venv/changed"
    marker.touch()
    try:
        run.run(root, *command, "install", "--offline")
    except AssertionError as error:
        assert "Unverified OpenCode runtime" in str(error), error
    else:
        raise AssertionError("Modified runtime accepted")
    marker.unlink()
    if not rollback:
        run.env["PATH"] = f"{Path.home()}/cli/bin:{run.env['PATH']}"
        check_servers(run, root, "linux", handle, 1)
    run.run(root, *command, "remove")
    assert set(parent.iterdir()) == {p.parent for p in receipts} - {target}
    run.run(root, "/bin/sh", "-ec", setup + remove)
    assert not target.exists() and not package.exists() and run.config.read_bytes() == original
    with run.host(root, "removed"):
        run.plugin_state(root, active=False)
        assert run.servers(root) == run.skills(root) == []


def main() -> None:
    active = {
        name
        for _, name in socket.if_nameindex()
        if int((Path("/sys/class/net") / name / "flags").read_text(), 16) & 1
    }
    if not __debug__ or os.getuid() == 0 or active != {"lo"}:
        raise SystemExit("Run the unprivileged OC-07 image with --network=none")
    print(ARCHIVE, hashlib.sha256(Path(ARCHIVE).read_bytes()).hexdigest(), flush=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), FixtureResponses) as provider,
    ):
        threading.Thread(target=provider.serve_forever, daemon=True).start()
        try:
            for rollback in (None, *ROLLBACK):
                run = Standalone(
                    Path(tmp) / (rollback or "private"),
                    "/usr/local/bin/opencode",
                    provider.server_port,
                )
                check(run, rollback)
        finally:
            provider.shutdown()


if __name__ == "__main__":
    main()
