"""Explicit checks and opt-in interactive update offers for the CLI."""

import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from argparse import Namespace
from contextlib import suppress
from http.client import HTTPException
from importlib import metadata
from pathlib import Path
from urllib.request import urlopen

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version

from synapse import __version__
from synapse.core.provenance import DISTRIBUTION_NAME
from synapse.core.watch.supervisor import WatchAlreadyRunning, WatchLock
from synapse.core.workspace import atomic_write_text, data_root

_DAY = 24 * 60 * 60
_PYPI = f"https://pypi.org/pypi/{DISTRIBUTION_NAME}/json"


def _read_state(filename: str = "updates.json") -> dict[str, object]:
    try:
        state = json.loads((data_root() / filename).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return state if isinstance(state, dict) else {}


def _save(state: dict[str, object]) -> None:
    atomic_write_text(data_root() / "updates.json", json.dumps(state) + "\n")


def _compatible(file: object) -> bool:
    if not isinstance(file, dict) or file.get("yanked"):
        return False
    requires = file.get("requires_python") or ""
    try:
        return isinstance(requires, str) and platform.python_version() in SpecifierSet(requires)
    except InvalidSpecifier:
        return False


def _latest(current: Version) -> Version:
    with urlopen(_PYPI, timeout=3) as response:
        payload = json.loads(response.read(4 * 1024 * 1024))
    if not isinstance(payload, dict) or not isinstance(payload.get("releases"), dict):
        raise ValueError("Invalid PyPI release metadata")
    latest = current
    for name, files in payload["releases"].items():
        try:
            candidate = Version(name)
        except InvalidVersion:
            continue
        if candidate <= latest or candidate.local or candidate.is_devrelease:
            continue
        if candidate.pre and (not current.is_prerelease or candidate.pre[0] != "rc"):
            continue
        if isinstance(files, list) and any(map(_compatible, files)):
            latest = candidate
    return latest


def _uv_tool() -> str | None:
    """Only update a registry installation in the active uv tool directory."""
    prefix = Path(sys.prefix).resolve()
    if not (prefix / "uv-receipt.toml").is_file() or not Path(__file__).resolve().is_relative_to(
        prefix
    ):
        return None
    uv = shutil.which("uv")
    if not uv:
        return None
    try:
        if metadata.distribution(DISTRIBUTION_NAME).read_text("direct_url.json") is not None:
            return None

        def tool_dir(*options: str) -> Path:
            output = subprocess.check_output(
                [uv, "tool", "dir", "--offline", "--no-config", *options],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            return Path(output.strip())

        if tool_dir() / DISTRIBUTION_NAME != prefix:
            return None
        binary = tool_dir("--bin") / ("synapse.exe" if sys.platform == "win32" else "synapse")
        if binary.is_absolute() and binary.resolve(strict=True).is_relative_to(prefix):
            return uv
    except (metadata.PackageNotFoundError, OSError, subprocess.SubprocessError):
        return None
    return None


def _install(pin: str) -> int:
    uv = _uv_tool()
    if uv:
        try:
            # "tool upgrade" conflicts with an existing exact release pin.
            result = subprocess.run(
                [uv, "tool", "install", "--force", "--no-config", pin], check=False
            )
        except OSError as exc:
            print(f"Could not run uv: {exc}", file=sys.stderr)
        else:
            if result.returncode == 0:
                print("Updated Synapse. Restart your MCP client.")
                return 0
    else:
        print("Could not verify a uv tool installation. No changes made.")
    print(f"To install as a uv tool, run: uv tool install --force {pin}")
    return 1


def _interactive() -> bool:
    return all(
        stream is not None and stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)
    )


def _check(state: dict[str, object], *, automatic: bool, report_only: bool = False) -> int:
    now = time.time()
    if automatic:
        checked = state.get("checked")
        if state.get("enabled") is not True:
            return 0
        if isinstance(checked, (int, float)) and 0 <= now - checked < _DAY:
            return 0
    if state.get("enabled") is True:
        state["checked"] = now
        _save(state)

    current = Version(__version__)
    latest = _latest(current)
    if latest == current:
        if not automatic:
            print(f"No newer compatible release found (installed {current}).")
        return 0
    if automatic and state.get("skipped") == str(latest):
        return 0
    pin = f"{DISTRIBUTION_NAME}=={latest}"
    print(f"Synapse {latest} is available (installed {current}).")
    if report_only or not _interactive():
        print(f"To install as a uv tool, run: uv tool install --force {pin}")
        return 0
    try:
        choice = input("Install now [y], skip this version [s], or later [Enter]? ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return 0
    if choice in {"y", "yes"}:
        return _install(pin)
    if choice in {"s", "skip"}:
        state["skipped"] = str(latest)
        _save(state)
        print(f"Skipping {latest} in automatic checks.")
    return 0


def run_update(args: Namespace) -> int:
    """Handle an explicit update request, bypassing the daily interval and skipped version."""
    state = _read_state()
    try:
        if args.skip is not None:
            state["skipped"] = str(Version(args.skip))
            _save(state)
            print(f"Skipping {state['skipped']} in automatic checks.")
            return 0
        if args.enable or args.disable or args.background:
            state["enabled"] = args.enable
            state["background"] = args.background
            _save(state)
            mode = "interactive" if args.enable else "background" if args.background else "disabled"
            print(f"Daily update checks are {mode}.")
            return 0
        return _check(state, automatic=False, report_only=args.check)
    except (OSError, HTTPException, ValueError) as exc:
        print(f"Update check failed: {exc}", file=sys.stderr)
        return 1


def maybe_offer_update(args: Namespace) -> None:
    """A failed courtesy check must not change the command's outcome."""
    if not _interactive() or any(
        getattr(args, flag, False) for flag in ("offline", "dry_run", "json")
    ):
        return
    with suppress(OSError, HTTPException, ValueError):
        state = _read_state()
        if "enabled" not in state and getattr(args, "command", "") in {"install", "setup"}:
            try:
                reply = input(
                    "Allow daily Synapse checks on PyPI? [y] interactive CLI only, "
                    "[b] background on MCP startup with agent reminders, [Enter] off: "
                )
            except (EOFError, KeyboardInterrupt):
                return
            state["enabled"] = reply.strip().lower() in {"y", "yes"}
            state["background"] = reply.strip().lower() == "b"
            _save(state)
        _check(state, automatic=True)


def _refresh_release() -> None:
    """Run only in the isolated helper. Never install packages or write preferences."""
    if _read_state().get("background") is not True:
        return
    latest = _latest(Version(__version__))
    result = {"installed": __version__, "latest": str(latest), "at": time.time()}
    atomic_write_text(data_root() / "update-release.json", json.dumps(result) + "\n")


def _launch_helper() -> None:
    with suppress(OSError, subprocess.SubprocessError):
        subprocess.run(
            [sys.executable, "-I", "-m", "synapse.cli.updates"],
            cwd=data_root(),
            env=dict(os.environ, SYNAPSE_DATA_DIR=str(data_root())),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )


def _recent(timestamp: object, days: int = 1) -> bool:
    return isinstance(timestamp, (int, float)) and 0 <= time.time() - timestamp < days * _DAY


def startup_notice() -> Version | None:
    """Schedule an opted-in check and return only previously cached version data."""
    if os.getenv("_SYNAPSE_PROBE") or _read_state().get("background") is not True:
        return None
    with (
        suppress(OSError, ValueError, OverflowError, RuntimeError, WatchAlreadyRunning),
        WatchLock.for_maintenance("updates"),
    ):
        state = _read_state()
        if state.get("background") is not True:
            return None
        schedule = _read_state("update-schedule.json")
        release = _read_state("update-release.json")
        due = not _recent(schedule.get("checked"))
        notice = None
        if release.get("installed") == __version__ and _recent(release.get("at"), 7):
            try:
                latest = Version(str(release.get("latest")))
            except InvalidVersion:
                latest = Version(__version__)
            if (
                latest > Version(__version__)
                and state.get("skipped") != str(latest)
                and (schedule.get("version") != str(latest) or not _recent(schedule.get("shown")))
            ):
                notice = latest
                schedule.update(version=str(latest), shown=time.time())
        if due:
            schedule["checked"] = time.time()
        if due or notice:
            atomic_write_text(data_root() / "update-schedule.json", json.dumps(schedule) + "\n")
        if due:
            threading.Thread(target=_launch_helper, daemon=True).start()
        return notice
    return None


if __name__ == "__main__":
    _refresh_release()
