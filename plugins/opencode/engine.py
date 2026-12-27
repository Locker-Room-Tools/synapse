"""Explicit setup and read-only launch of the pinned OpenCode runtime."""

import argparse
import hashlib
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
PIN = PACKAGE / "requirements.txt"


def verify(target: Path, version: str) -> Path:
    runtime = target / "venv"
    receipt = target / "sha256"
    if (
        any(p.is_symlink() or p.is_junction() for p in (target, runtime, receipt))
        or not runtime.is_dir()
        or set(target.iterdir()) != {runtime, receipt}
        or not receipt.is_file()
        or receipt.read_bytes() != shared["digest"](runtime).encode("ascii")
    ):
        raise ValueError(
            f"Unverified OpenCode runtime at {target}. Stop OpenCode and inspect this directory "
            "before moving it aside and repeating setup."
        )
    python = runtime / "bin/python"
    actual = subprocess.check_output(
        [python, "-IB", "-c", "import synapse; print(synapse.__version__)"], text=True
    ).strip()
    if actual != version:
        raise ValueError(f"Expected Synapse {version}, found {actual}")
    return python


def install(target: Path, version: str, offline: bool) -> None:
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("Install uv or add it to PATH before setting up the OpenCode engine")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("UV_", "PIP_", "PYTHON"))}
    for key in ("UV_CACHE_DIR", "UV_OFFLINE"):
        if key in os.environ:
            env[key] = os.environ[key]
    command = [str(Path(uv).absolute()), "--no-config", "--no-python-downloads"]
    if offline:
        command.append("--offline")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "stage"
        stage.mkdir()
        runtime = str(stage / "venv")
        for args in (
            ["venv", "--no-project", "--relocatable", "--python", sys.executable, runtime],
            [
                "pip",
                "install",
                "--python",
                runtime,
                "--no-build",
                "--link-mode",
                "copy",
                "--default-index",
                "https://pypi.org/simple",
                "-r",
                str(PIN),
            ],
        ):
            try:
                subprocess.run([*command, *args], env=env, cwd=stage, check=True)
            except subprocess.CalledProcessError as error:
                if not offline or args[0] != "pip":
                    raise
                raise ValueError(
                    f"Offline installation of Synapse {version} failed. Check the uv error above. "
                    "Stop on integrity errors. For missing packages, set UV_CACHE_DIR to a "
                    "prepared uv cache with compatible wheels for the engine and its "
                    "dependencies, then retry install --offline. Only use install --pypi "
                    "if network access is approved."
                ) from error
        (stage / "sha256").write_text(shared["digest"](stage / "venv"), "ascii")
        verify(stage, version)
        stage.rename(target)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    sources = commands.add_parser("install").add_mutually_exclusive_group(required=True)
    sources.add_argument("--offline", action="store_true")
    sources.add_argument("--pypi", action="store_true")
    commands.add_parser("remove")
    commands.add_parser("serve").add_argument("--workspace", required=True)
    args = parser.parse_args()
    version = shared["minimum"]()
    root = Path.home() / ".local/share/synapse/opencode"
    if root.is_symlink() or root.is_junction():
        raise ValueError(f"Unexpected linked runtime directory at {root}")
    target = root / hashlib.sha256(PIN.read_bytes()).hexdigest()
    if not os.path.lexists(target):
        if args.action == "remove":
            return
        if args.action != "install":
            raise ValueError("Run explicit OpenCode engine setup first")
        install(target, version, args.offline)
    python = verify(target, version)
    if args.action == "remove":
        shutil.rmtree(target)
    elif args.action == "serve":
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
        os.execv(
            python, [str(python), "-IB", "-m", "synapse", "serve", "--workspace", args.workspace]
        )
    else:
        print(f"Synapse {version} ready at {python}")


if __name__ == "__main__":
    if sys.version_info < (3, 12) or os.name != "posix":
        raise SystemExit("Managed setup requires Python 3.12+ on POSIX")
    if (PACKAGE / "pack.py").exists() or not PIN.is_file():
        raise SystemExit("Run engine.py from the installed package, not the checkout")
    try:
        # Load the marketplace pin parser and receipt digest without running its launcher.
        shared = runpy.run_path(str(PACKAGE / "bootstrap.py"))
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"OpenCode engine failed. {error}") from error
