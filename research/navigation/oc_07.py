"""Verify private and staged OpenCode archives in the isolated Linux CI container."""

import base64
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from research.navigation import oc_04, oc_06
from research.navigation.oc_02 import check_servers
from research.navigation.oc_03 import SOURCE
from research.navigation.oc_04 import Standalone
from research.navigation.opencode_09x_09 import FixtureResponses

# Published rollback fixture from v0.9.2.
PREVIOUS = (
    "locker-room-tools-synapse-mcp==0.9.2 --hash=sha256:"
    "91eee9198032f0f491bdbfa70e2bbc12649bad3898e13178497b7c2970670d1b\n"
)


def stage(out: Path) -> None:
    private, _ = oc_04.release(out)
    oc_06.reject_bad_packages(out / "fixture")
    with tarfile.open(private) as tar:
        tar.extractall(out, filter="data")
    package = out / "package"
    spec = package / "package.json"
    manifest = json.loads(spec.read_bytes())
    assert manifest.pop("private") is True
    spec.write_text(json.dumps(manifest, indent=2) + "\n")
    (out / "previous.txt").write_text(PREVIOUS)
    subprocess.run(
        [sys.executable, str(SOURCE / "pack.py"), "--public", str(out / "current")],
        check=True,
    )
    for name in ("repeat-current", "previous"):
        if name == "previous":
            (package / "requirements.txt").write_text(PREVIOUS)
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
        data = (dest / private.name).read_bytes()
        sri = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
        assert report["integrity"] == sri
        with tarfile.open(dest / private.name) as packed, tarfile.open(private) as source:
            assert sorted(packed.getnames()) == sorted(source.getnames())
            for member in packed:
                stream = packed.extractfile(member)
                assert member.isfile() and stream
                assert stream.read() == (out / member.name).read_bytes()
        print(name, hashlib.sha256(data).hexdigest(), sri)
    assert (out / "current" / private.name).read_bytes() == (
        out / "repeat-current" / private.name
    ).read_bytes()
    release = out / "release"
    release.mkdir()
    private.rename(release / private.name)


def check(run: Standalone, profile: str) -> None:
    root = run.path / "root"
    root.mkdir()
    run.sandbox = []  # Docker provides isolation, including a loopback-only network.
    del run.env["SYNAPSE_SMOKE_SKILL"]
    run.env["UV_CACHE_DIR"] = os.environ["UV_CACHE_DIR"]
    run.env["UV_OFFLINE"] = "1"
    original = run.config.read_bytes()
    print(run.run(root, run.binary, "--version"), flush=True)
    run.run(root, "git", "init", "-q")
    run.fixture(root, "Alpha.cs", 42)
    directory = "release" if profile == "private" else "current"
    (candidate,) = Path(directory).glob("locker-room-tools-synapse-opencode-*.tgz")
    with tarfile.open(candidate) as tar:
        readme = tar.extractfile("package/README.md")
        assert readme
        install, remove, *_ = re.findall(r"```sh\n(.*?)```", readme.read().decode(), re.S)
    setup = install.split("mkdir -p", 1)[0]
    package = run.config.parent / "synapse-local/node_modules/@locker-room-tools/synapse-opencode"
    command = ("python3", "-IBS", str(package / "engine.py"))
    parent = Path(run.env["HOME"]) / ".local/share/synapse/opencode"
    receipts: dict[Path, int] = {}
    handle = ""
    phases = ("initial", "upgrade", "rollback") if profile == "upgrade" else ("managed",)
    for phase in phases:
        old = phase in ("initial", "rollback")
        archive = Path("previous") / candidate.name if old else candidate
        run.env["archive"] = str(archive.resolve())
        update = setup + 'install_synapse_archive "$archive"'
        run.run(root, "/bin/sh", "-ec", update if receipts else install)
        with tarfile.open(archive) as tar:
            for member in tar:
                stream = tar.extractfile(member)
                path = package / member.name.removeprefix("package/")
                assert stream and stream.read() == path.read_bytes(), member.name
        manifest = json.loads((package / "package.json").read_bytes())
        assert manifest["name"] == "@locker-room-tools/synapse-opencode"
        assert candidate.name == f"locker-room-tools-synapse-opencode-{manifest['version']}.tgz"
        assert manifest["license"] == "MIT"
        if profile != "private":
            assert "private" not in manifest
        else:
            assert manifest["private"] is True
        assert manifest["repository"]["directory"] == "plugins/opencode"
        assert not manifest.get("scripts") and not manifest.get("dependencies")
        pin = (package / "requirements.txt").read_bytes()
        assert pin == (PREVIOUS.encode() if old else Path("/opt/pin.txt").read_bytes())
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
    if profile != "upgrade":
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
    with (
        tempfile.TemporaryDirectory() as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), FixtureResponses) as provider,
    ):
        threading.Thread(target=provider.serve_forever, daemon=True).start()
        try:
            for profile in ("private", "distribution", "upgrade"):
                run = Standalone(
                    Path(tmp) / profile, "/usr/local/bin/opencode", provider.server_port
                )
                check(run, profile)
        finally:
            provider.shutdown()


if __name__ == "__main__":
    main()
