"""Install the private tarball and navigate in the isolated Linux CI container."""

import json
import os
import re
import socket
import tarfile
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from research.navigation.oc_02 import check_servers
from research.navigation.oc_04 import Standalone
from research.navigation.opencode_09x_09 import FixtureResponses


def check(run: Standalone) -> None:
    root = run.path / "root"
    root.mkdir()
    run.sandbox = []  # Docker provides isolation, including a loopback-only network.
    run.env["UV_CACHE_DIR"] = os.environ["UV_CACHE_DIR"]
    run.env["UV_OFFLINE"] = "1"
    run.env["archive"] = str(Path("synapse-opencode-0.2.0.tgz").resolve())
    original = run.config.read_bytes()
    print(run.run(root, run.binary, "--version"), flush=True)
    run.run(root, "git", "init", "-q")
    run.fixture(root, "Alpha.cs", 42)
    with tarfile.open(run.env["archive"]) as tar:
        readme = tar.extractfile("package/README.md")
        assert readme
        install, remove, *_ = re.findall(r"```sh\n(.*?)```", readme.read().decode(), re.S)
        run.run(root, "/bin/sh", "-ec", install)
        package = run.config.parent / "synapse-local/node_modules/synapse-opencode"
        for member in tar:
            stream = tar.extractfile(member)
            path = package / member.name.removeprefix("package/")
            assert stream and stream.read() == path.read_bytes(), member.name
    manifest = json.loads((package / "package.json").read_bytes())
    assert manifest["name"] == "synapse-opencode" and manifest["version"] == "0.2.0"
    assert manifest["license"] == "MIT" and manifest["private"] is True
    assert manifest["repository"]["directory"] == "plugins/opencode"
    assert not manifest.get("scripts") and not manifest.get("dependencies")
    command = ("python3", "-IBS", str(package / "engine.py"))
    print(run.run(root, *command, "install", "--offline"), flush=True)
    (target,) = (Path(run.env["HOME"]) / ".local/share/synapse/opencode").iterdir()
    marker = target / "venv/changed"
    marker.touch()
    try:
        run.run(root, *command, "install", "--offline")
    except AssertionError as error:
        assert "Unverified OpenCode runtime" in str(error), error
    else:
        raise AssertionError("Modified runtime accepted")
    marker.unlink()
    with run.host(root, "managed"):
        run.plugin_state(root, active=True)
        run.check_skill(root, 1)
        handle = run.roundtrip(root, "managed", "Alpha.cs", 42)
        assert len(run.servers(root)) == 1
    run.env["PATH"] = f"{Path.home()}/cli/bin:{run.env['PATH']}"
    check_servers(run, root, "linux", handle, 1)
    run.run(root, *command, "remove")
    run.run(root, "/bin/sh", "-ec", install.split("mkdir -p", 1)[0] + remove)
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
        run = Standalone(Path(tmp), "/usr/local/bin/opencode", provider.server_port)
        threading.Thread(target=provider.serve_forever, daemon=True).start()
        try:
            check(run)
        finally:
            provider.shutdown()


if __name__ == "__main__":
    main()
