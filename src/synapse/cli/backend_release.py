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


def _check_sdk(family: str, root: Path) -> None:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("Release helpers require macOS arm64.")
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
        if identity.splitlines() != [b"darwin", b"arm64", b"go1.26.2"]:
            raise ValueError("Expected the macOS arm64 Go 1.26.2 SDK.")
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
            re.search(rb"(?m)^\s*RID:\s+osx-arm64\s*$", info)
            and re.search(rb"(?m)^\s*11\.0\.\d+ \[.+/sdk\]$", info)
            and re.search(rb"(?m)^\s*Microsoft\.NETCore\.App 11\.0\.\d+ \[", info)
        ):
            raise ValueError("Expected a macOS arm64 .NET 11 SDK and runtime.")


_PINS = {
    "go": (
        "synapse-go-{version}-darwin-arm64-go1.26.2",
        4911298,
        "c58b2271b715c487eefb06436d93310d87d3608235ea8a6616d0e9f9c9dd1ffc",
    ),
    "csharp": (
        "synapse-roslyn-{version}-osx-arm64-net11.0.zip",
        9258961,
        "c7f6aa6f52c113f3f002d4fd789a44c8193b58ecbe59190642cf2d83d04ad63e",
    ),
}
_ROSLYN_PROVIDER = (
    "Microsoft.CodeAnalysis.CSharp, "
    "Version=5.9.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35"
)


def release_asset(family: str) -> tuple[str, int, str]:
    pattern, size, digest = _PINS[family]
    return pattern.format(version=__version__), size, digest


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
