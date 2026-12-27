"""Rehearse an offline OpenCode release and standalone installation on macOS."""

import argparse
import errno
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

from research.navigation import oc_05, oc_06
from research.navigation.oc_02 import check_servers
from research.navigation.oc_03 import FILES, SOURCE
from research.navigation.opencode_09x_09 import ROOT, FixtureResponses, Replay


def release(out: Path, *, public: bool = False) -> tuple[Path, Path]:
    flags = ["--public"] if public else []

    def build(source: Path, dest: Path) -> Path:
        result = subprocess.run(
            [sys.executable, str(source / "pack.py"), *flags, str(dest)],
            check=True,
            text=True,
            stdout=subprocess.PIPE,
        )
        archive = Path(result.stdout.strip())
        with tarfile.open(archive, "r:gz") as tar:
            assert sorted(tar.getnames()) == sorted("package/" + name for name in FILES)
            for member in tar:
                assert member.isfile()
                stream = tar.extractfile(member)
                assert stream
                expected = source.parents[1] / FILES[
                    member.name.removeprefix("package/")
                ].relative_to(ROOT)
                if public and member.name == "package/package.json":
                    manifest = json.loads(expected.read_bytes())
                    assert manifest.pop("private") is True
                    assert json.load(stream) == manifest
                else:
                    assert stream.read() == expected.read_bytes()
        print(archive.name, hashlib.sha256(archive.read_bytes()).hexdigest(), flush=True)
        return archive

    first = build(SOURCE, out)
    assert first.read_bytes() == build(SOURCE, out / "repeat").read_bytes()
    fixture = out / "fixture"
    for path in (*FILES.values(), SOURCE / "pack.py"):
        target = fixture / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    source = fixture / SOURCE.relative_to(ROOT)
    spec = source / "package.json"
    manifest = json.loads(spec.read_bytes())
    assert manifest["private"] is True
    spec.write_text(json.dumps({**manifest, "private": False}))
    rejected = subprocess.run(
        [sys.executable, str(source / "pack.py"), *flags, str(out / "unsafe")], capture_output=True
    )
    assert rejected.returncode and b"private package" in rejected.stderr
    assert not (out / "unsafe").exists()
    major, minor, patch = manifest["version"].split(".")
    manifest["version"] = f"{major}.{minor}.{int(patch) + 1}"
    spec.write_text(json.dumps(manifest))
    with (fixture / FILES["skills/synapse-code-context/SKILL.md"].relative_to(ROOT)).open("a") as f:
        f.write("\nOC-04 upgrade control.\n")
    return first, build(source, out)


def engine(path: Path) -> Path:
    runtime = path / "runtime"
    wheels = path / "wheels"
    uv = ["uv", "--offline", "--no-python-downloads"]
    subprocess.run([*uv, "build", "--wheel", "--out-dir", str(wheels)], check=True)
    subprocess.run([*uv, "venv", str(runtime)], check=True)
    (wheel,) = wheels.glob("*.whl")
    subprocess.run(
        [
            *uv,
            "pip",
            "install",
            "--python",
            str(runtime / "bin/python"),
            str(wheel),
        ],
        check=True,
    )
    return runtime / "bin"


class Standalone(Replay):
    plugin_id = "synapse.opencode"

    def check_skill(self, root: Path, revision: int) -> None:
        (skill,) = self.skills(root)
        package = (
            self.config.parent / "synapse-local/node_modules/@locker-room-tools/synapse-opencode"
        )
        path = Path(skill["path"]).resolve()
        assert path == package / "skills/synapse-code-context/SKILL.md"
        assert skill["content"] == path.read_text().split("---", 2)[2].strip()
        assert ("OC-04 upgrade control." in skill["content"]) == (revision == 2)


def rehearse(
    run: Standalone, archives: tuple[Path, Path], runtime: Path, managed: bool, cold: bool
) -> None:
    root = run.path / "root"
    root.mkdir()
    original = run.config.read_bytes()
    del run.env["SYNAPSE_SMOKE_SKILL"]
    node = shutil.which("node")
    assert node
    run.env["PATH"] = f"{Path(node).parent}:/usr/bin:/bin"
    run.sandbox[-1] += f"\n(deny file-read* (subpath {json.dumps(str(ROOT))}))"
    run.run(root, "/bin/sh", "-ec", 'test ! -r "$1/package.json"', "probe", str(SOURCE))
    run.run(root, "git", "init", "-q")
    run.fixture(root, "Alpha.cs", 42)
    for key, archive in zip(("archive", "new_archive"), archives, strict=True):
        run.env[key] = shutil.copyfile(archive, run.path / archive.name).as_posix()
    install, remove, *_ = re.findall(r"```sh\n(.*?)```", (SOURCE / "README.md").read_text(), re.S)
    setup = install.split("mkdir -p", 1)[0]
    if cold:
        assert not (Path(run.env["HOME"]) / ".npm").exists()
        assert not Path(run.env["XDG_CACHE_HOME"]).exists()
    run.run(root, "/bin/sh", "-ec", install)
    with run.host(root, "missing-engine"):
        run.plugin_state(root, active=True)
        run.check_skill(root, 1)
        for _ in range(100):
            (server,) = run.servers(root)
            if server["status"]["status"] == "failed":
                break
            time.sleep(0.1)
        assert (
            "NotFound" in server["status"]["error"] and "synapse serve" in server["status"]["error"]
        )
    if managed:
        oc_05.preview(run, archives[0], cold)
        target = oc_05.setup(run, root, cold)
    run.env["PATH"] = f"{runtime}:{run.env['PATH']}"
    probe = "import socket; print(socket.socket().connect_ex(('198.51.100.1', 443)))"
    assert int(run.run(root, "python", "-c", probe)) == errno.EPERM
    print(run.run(root, "synapse", "--version"))
    missing = run.path / "missing"
    missing.mkdir()
    run.run(missing, "git", "init", "-q")
    (missing / "subject.py").write_text("def IdentifyRoot() -> int: return 42\n")
    with run.host(missing, "missing-grammar"):
        (state,) = run.tool_states(missing, "missing-grammar")
        assert "Missing tree-sitter grammars for this workspace: python" in state["output"]
        assert "synapse grammars install" in state["output"]
    handles = set()
    for phase, key, revision in (
        ("initial", "archive", 1),
        ("upgrade", "new_archive", 2),
        ("rollback", "archive", 1),
    ):
        if phase != "initial":
            run.run(root, "/bin/sh", "-ec", setup + f'install_synapse_archive "${key}"')
        package = (
            run.config.parent / "synapse-local/node_modules/@locker-room-tools/synapse-opencode"
        )
        with tarfile.open(run.env[key]) as tar:
            for member in tar:
                stream = tar.extractfile(member)
                assert (
                    stream
                    and stream.read()
                    == (package / member.name.removeprefix("package/")).read_bytes()
                )
        with run.host(root, phase):
            run.plugin_state(root, active=True)
            run.check_skill(root, revision)
            handle = run.roundtrip(root, phase, "Alpha.cs", 42)
            assert len(run.servers(root)) == 1
            handles.add(handle)
        check_servers(run, root, phase, handle, revision)
        assert run.config.read_bytes() == original
    assert len(handles) == 1
    if managed:
        for _ in range(2):
            run.run(root, "python3", "-IBS", str(package / "engine.py"), "remove")
        assert not target.exists()
        with run.host(root, "cli-fallback"):
            assert run.roundtrip(root, "cli-fallback", "Alpha.cs", 42) in handles
    run.run(root, "/bin/sh", "-ec", setup + remove)
    assert not package.exists() and run.config.read_bytes() == original
    with run.host(root, "removed"):
        run.plugin_state(root, active=False)
        assert run.servers(root) == run.skills(root) == []


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--public", action="store_true", help="Test the distribution tarball")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--oc-05", action="store_true")
    modes.add_argument(
        "--oc-06-pypi",
        action="store_true",
        help="Download the pinned engine and dependencies from PyPI into an empty cache",
    )
    args = parser.parse_args()
    out = args.directory.resolve()
    if not __debug__ or sys.platform != "darwin" or not out.is_relative_to(ROOT / ".ai"):
        raise SystemExit("Use macOS, assertions enabled and a fresh directory under .ai")
    out.mkdir(parents=True, exist_ok=False)
    binary = shutil.which("opencode")
    assert binary
    archives = release(out, public=args.public)
    if args.oc_06_pypi:
        oc_06.reject_bad_packages(out / "fixture")
    with (
        tempfile.TemporaryDirectory(dir="/private/tmp") as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), FixtureResponses) as provider,
    ):
        path = Path(tmp)
        runtime = path / "runtime/bin" if args.oc_06_pypi else engine(path)
        run = Standalone(path, binary, provider.server_port)
        threading.Thread(target=provider.serve_forever, daemon=True).start()
        try:
            rehearse(run, archives, runtime, args.oc_05 or args.oc_06_pypi, args.oc_06_pypi)
        finally:
            provider.shutdown()
            for file in (*path.glob("*.jsonl"), *path.glob("*.log")):
                shutil.copyfile(file, out / file.name)
            for root in ("root", "missing"):
                if (path / root).is_dir() and (runtime / "synapse").exists():
                    run.run(
                        path,
                        str(runtime / "synapse"),
                        "watch",
                        "stop",
                        "--workspace",
                        str(path / root),
                    )


if __name__ == "__main__":
    main()
