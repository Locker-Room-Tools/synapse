"""Install the shared plugin runtime before starting the local MCP server."""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent
PIN = PLUGIN / "requirements.txt"
VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"


def minimum() -> str:
    match = re.fullmatch(
        rf"locker-room-tools-synapse-mcp==({VERSION}) --hash=sha256:[a-f0-9]{{64}}",
        PIN.read_text(encoding="ascii").strip(),
    )
    if not match:
        raise ValueError("Invalid Synapse plugin release pin")
    return match[1]


def digest(runtime: Path) -> str:
    """Bind the receipt to the installed files and interpreter links."""
    result = hashlib.sha256()
    for path in sorted(runtime.rglob("*")):
        if path.is_junction():
            raise ValueError(f"Unexpected junction in Synapse runtime at {path}")
        if path.is_symlink():
            content = b"link:" + os.fsencode(path.readlink())
        elif path.is_dir():
            continue
        elif path.is_file():
            with path.open("rb") as stream:
                content = hashlib.file_digest(stream, "sha256").digest()
        else:
            raise ValueError(f"Unexpected file in Synapse runtime at {path}")
        result.update(os.fsencode(path.relative_to(runtime)) + b"\0" + content + b"\0")
    return result.hexdigest()


def install(root: Path, target: Path) -> None:
    uv = os.environ["UV"]
    os.environ.pop("UV_NO_VERIFY_HASHES", None)
    print(f"Installing Synapse {target.name} for the plugin...", file=sys.stderr)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "stage"
        runtime = stage / "venv"
        stage.mkdir()
        for args in (
            [
                "venv",
                "--no-project",
                "--relocatable",
                "--managed-python",
                "--python",
                "3.12",
                str(runtime),
            ],
            [
                "pip",
                "install",
                "--python",
                str(runtime),
                "--no-build",
                "--link-mode",
                "copy",
                "-r",
                str(PIN),
            ],
        ):
            subprocess.run(
                [uv, "--no-config", *args],
                cwd=stage,
                stdin=subprocess.DEVNULL,
                stdout=sys.stderr,
                check=True,
            )
        (stage / "sha256").write_text(digest(runtime), encoding="ascii")
        # A concurrent first launch may have published its complete environment first.
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise


def runtime_for(root: Path, required: str) -> Path:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.is_junction():
        raise ValueError(f"Unexpected linked Synapse runtime directory at {root}")
    versions = [p.name for p in root.iterdir() if re.fullmatch(VERSION, p.name)]
    version = max([required, *versions], key=lambda v: tuple(map(int, v.split("."))))
    target = root / version
    if not os.path.lexists(target):
        install(root, target)
    runtime = target / "venv"
    receipt = target / "sha256"
    if (
        any(p.is_symlink() or p.is_junction() for p in (target, runtime, receipt))
        or not runtime.is_dir()
        or not receipt.is_file()
        or receipt.read_text(encoding="ascii") != digest(runtime)
    ):
        raise ValueError(f"Unverified Synapse runtime at {target}. Review it before reconnecting.")
    return runtime


def serve(version: str) -> None:
    from synapse import __version__
    from synapse.core.languages import install_grammars, missing_grammars
    from synapse.mcp.server import run

    if __version__ != version:
        raise ValueError(f"Expected Synapse {version}, found {__version__}")
    if missing_grammars():
        print("Installing missing Synapse grammars...", file=sys.stderr)
        install_grammars()
        if missing_grammars():
            raise RuntimeError("Synapse grammar installation incomplete. Reconnect to retry.")
    if Path.cwd().resolve() == PLUGIN:
        os.environ["_SYNAPSE_PLUGIN_CWD"] = "1"
    run()


def main() -> None:
    if len(sys.argv) == 2:
        serve(sys.argv[1])
        return
    root = Path.home() / ".local" / "share" / "synapse" / "plugin-runtimes"
    runtime = runtime_for(root, minimum())
    python = runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    os.environ.pop("VIRTUAL_ENV", None)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    args = [str(python), "-I", "-B", str(PLUGIN / "bootstrap.py"), runtime.parent.name]
    if os.name == "nt":
        raise SystemExit(subprocess.call(args))
    os.execv(python, args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Synapse plugin setup failed. {exc}") from exc
