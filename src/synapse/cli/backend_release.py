"""Fetch the native helper set only for an explicit by-name install."""

import http.client
import os
import platform
import re
import shutil
import subprocess
import urllib.request
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from synapse import __version__

_REPO = "Locker-Room-Tools/synapse"


def _tool(name: str) -> str:
    path = shutil.which(name)
    if not path or not Path(path).is_absolute():
        raise ValueError(f"Install {name} on PATH first.")
    return path


def _target() -> str:
    match platform.system(), platform.machine():
        case "Darwin", "arm64":
            return "darwin-arm64"
        case "Linux", "x86_64":
            return "linux-amd64"
        case "Windows", "AMD64":
            return "windows-amd64"
        case _:
            raise ValueError("Release helpers require macOS arm64, Linux x86_64 or Windows x64.")


_RIDS = {"darwin-arm64": "osx-arm64", "linux-amd64": "linux-x64", "windows-amd64": "win-x64"}


def _check_sdk(family: str, root: Path) -> None:
    target = _target()
    if family == "go":
        identity = subprocess.check_output(
            [_tool("go"), "env", "GOHOSTOS", "GOHOSTARCH", "GOVERSION"],
            cwd=root,
            env=dict(
                os.environ,
                GOENV="off",
                GOFLAGS="",
                GOWORK="off",
                GOTOOLCHAIN="local",
                GOPROXY="off",
            ),
            timeout=10,
        )
        if identity.splitlines() != [*target.encode().split(b"-"), b"go1.26.2"]:
            raise ValueError(f"Expected the {target} Go 1.26.2 SDK.")
    else:
        info = subprocess.check_output(
            [_tool("dotnet"), "--info"],
            cwd=root,
            env=dict(
                os.environ,
                DOTNET_CLI_UI_LANGUAGE="en-US",
                DOTNET_CLI_TELEMETRY_OPTOUT="1",
                DOTNET_GENERATE_ASPNET_CERTIFICATE="false",
                DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="1",
            ),
            timeout=15,
        )
        if not (
            re.search(rb"(?m)^\s*RID:\s+" + _RIDS[target].encode() + rb"\s*$", info)
            and re.search(rb"(?m)^\s*11\.0\.\d+ \[.+[/\\]sdk\]\r?$", info)
            and re.search(rb"(?m)^\s*Microsoft\.NETCore\.App 11\.0\.\d+ \[", info)
        ):
            raise ValueError(f"Expected the {_RIDS[target]} .NET 11 SDK and runtime.")


_PINS = {
    ("windows-amd64", "go"): (
        5386240,
        "0077b5339cee9f3c9b84838cff6adec571ca834e48a40f6404aa6a70f2a900ba",
    ),
    ("windows-amd64", "csharp"): (
        9282180,
        "a0ebbf24c0c8fd9fd3ed7574e0fcff6315768ef73bf8163a7ebd3ab404d45830",
    ),
    ("darwin-arm64", "go"): (
        4911298,
        "c58b2271b715c487eefb06436d93310d87d3608235ea8a6616d0e9f9c9dd1ffc",
    ),
    ("darwin-arm64", "csharp"): (
        9258961,
        "c7f6aa6f52c113f3f002d4fd789a44c8193b58ecbe59190642cf2d83d04ad63e",
    ),
    ("linux-amd64", "go"): (
        5193890,
        "5946eb0d274f0455ec03e6e8444c81fa718c7e6f558e33b063d9710fc1bfc54b",
    ),
    ("linux-amd64", "csharp"): (
        9259810,
        "5bd78772ad35809eefc4309037de7958d93cf5d66adfd0fdf9929840a5b0e6c7",
    ),
}
_ROSLYN_PROVIDER = (
    "Microsoft.CodeAnalysis.CSharp, "
    "Version=5.9.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35"
)


def release_asset(family: str) -> tuple[str, int, str]:
    target = _target()
    size, digest = _PINS[target, family]
    name = (
        f"synapse-go-{__version__}-{target}-go1.26.2"
        if family == "go"
        else f"synapse-roslyn-{__version__}-{_RIDS[target]}-net11.0.zip"
    )
    if target == "windows-amd64" and family == "go":
        name += ".exe"
    return name, size, digest


def stage_release(family: str, stage: Path) -> str:
    """Download only the selected helper. Authenticate bytes before extraction or execution."""
    if (
        not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:(?:[ab]|rc)[0-9]+)?", __version__)
        or __version__ == "0.0.0"
    ):
        raise ValueError("Cannot determine a supported installed Synapse version.")
    name, size, digest = release_asset(family)
    url = f"https://github.com/{_REPO}/releases/download/v{__version__}/{name}"
    try:
        _check_sdk(family, stage.parent)
        with urllib.request.urlopen(url, timeout=60) as response:
            if not response.geturl().startswith("https://"):
                raise ValueError("Expected HTTPS.")
            payload = response.read(size + 1)
        if len(payload) != size or sha256(payload).hexdigest() != digest:
            raise ValueError("Release asset does not match the installed Synapse package.")
        stage.mkdir(mode=0o700)
        if family == "go":
            helper = stage / "synapse-go"
            helper.write_bytes(payload)
            helper.chmod(0o755)
            return digest
        with ZipFile(BytesIO(payload)) as archive:
            archive.extractall(stage / "roslyn")
        return _ROSLYN_PROVIDER
    except (
        OSError,
        http.client.HTTPException,
        ValueError,
        BadZipFile,
        subprocess.SubprocessError,
    ) as exc:
        raise ValueError(f"Cannot install {family} from {url}. {exc}") from exc
