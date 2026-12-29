"""Run from the fresh release wheel with an isolated HOME and preinstalled grammars."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

from synapse.cli.backend_release import release_asset
from synapse.cli.main import main
from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop


async def check(root: Path, language: str, *, restart: bool, revoked: bool = False) -> None:
    if language == "go":
        provider, entry, destination = "go/packages", "go.work", "rates/rates.go"
        source = root / "api/api.go"
        body = (
            'package api\nimport "example.org/rates"\n'
            "func Total() int { return rates.Price[int](7) }\n"
        )
    else:
        provider, entry, destination = "Roslyn", "Api/Api.csproj", "Library/Library.cs"
        source = root / "Api/Api.cs"
        body = "class Api { static int Total() => Library.Price(); }\n"
    if not restart:
        source.write_text(body)
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-I",
            "-m",
            "synapse",
            "serve",
            "--workspace",
            str(root),
            "--approve-manifest",
            entry,
        ],
        env=dict(os.environ, _SYNAPSE_PROBE="1"),
        cwd=root.parent,
    )
    try:
        async with (
            asyncio.timeout(120),
            stdio_client(params) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                reply = await client.call_tool(tool, kwargs)
                assert not reply.isError, reply
                (item,) = reply.content
                assert isinstance(item, TextContent)
                return dict(json.loads(item.text))

            page = await call("synapse_orient", terms=["Total", "Price", "Other"])
            fields = page["match_fields"]
            handles = {row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]}
            caller = handles["Total"]
            if revoked:
                tools = await client.list_tools()
                inspect = next(t for t in tools.tools if t.name == "synapse_inspect")
                assert '"definition"' not in json.dumps(inspect.inputSchema["properties"]["mode"])
                result = await call("synapse_inspect", symbols=[caller])
                assert "Other" in json.dumps(result["symbols"])
                print(provider, "revoked, structural inspection available", flush=True)
                return
            for name in ["Other"] if restart else ["Price", "Other"]:
                if name == "Other" and not restart:
                    source.write_text(body.replace("Price", "Other"))
                target = handles[name]
                while True:
                    path = await call("synapse_inspect", symbols=[caller, target], mode="path")
                    if path["status"] == "found":
                        break
                    await asyncio.sleep(0.2)
                assert path["coverage"]["scope"] == "verified-backend-calls"
                assert path["coverage"]["provider"] == provider
                assert [node["h"] for node in path["nodes"]] == [caller, target]
                assert [hop["res"] for hop in path["hops"]] == ["backend"]
                decoy = handles["Price" if name == "Other" else "Other"]
                miss = await call("synapse_inspect", symbols=[caller, decoy], mode="path")
                assert miss["status"] == "not-found" and "hops" not in miss, miss
                while True:
                    hit = await call(
                        "synapse_inspect",
                        symbols=[caller],
                        mode="definition",
                        line=len(body.splitlines()),
                        column=body.splitlines()[-1].index("Price") + 1,
                    )
                    if hit.get("definition_rejected") != "pending":
                        break
                    await asyncio.sleep(0.2)
                assert hit["coverage"]["scope"] == f"saved-{language}-definition"
                definition = hit["definition"]
                assert definition["provider"] == provider and definition["h"] == target
                assert definition["file"] == destination
                print(provider, name, destination, "restart" if restart else "live", flush=True)
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


def smoke(work: Path, stage: Path, manifest: Path, *, session_only: bool) -> None:
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in os.environ
    os.environ["SYNAPSE_DATA_DIR"] = str(work / "data")
    data = json.loads(manifest.read_bytes())
    assert version("locker-room-tools-synapse-mcp") == data["wheel_version"]
    if not session_only:
        for family in ("go", "csharp"):
            asset = data[family]
            assert release_asset(family) == (asset["filename"], asset["size"], asset["sha256"]), (
                family
            )
    executable = "synapse-go.exe" if os.name == "nt" else "synapse-go"
    for args in (
        ["go", "--helper", str(stage / executable), "--sha256", data["go"]["sha256"]],
        ["csharp", "--package", str(stage / "roslyn")],
    ):
        command = [sys.executable, "-I", "-m", "synapse", "backend", "install", *args]
        selected = subprocess.check_output(command, cwd=work)
        active = work / "data/managed" / args[0] / "active"
        initial = active.read_bytes()
        if args[0] == "go":
            invalid = [*command[:-1], "0" * 64]
        else:
            broken = shutil.copytree(stage / "roslyn", work / "broken")
            next((broken / "BuildHost-netcore").glob("*.BuildHost.dll")).unlink()
            invalid = [*command[:-1], str(broken)]
        failure = subprocess.run(invalid, cwd=work, capture_output=True)
        assert failure.returncode == 2 and active.read_bytes() == initial, failure
        assert selected == subprocess.check_output(command, cwd=work)
    if not session_only:
        # Exercise SDK preflight and activation from an empty profile before publication.
        os.environ["SYNAPSE_DATA_DIR"] = str(work / "by-name")
        for family in ("go", "csharp"):
            name = data[family]["filename"]
            url = f"https://github.com/Locker-Room-Tools/synapse/releases/download/v{data['wheel_version']}/{name}"
            with patch("urllib.request.urlopen") as download:
                response = download.return_value.__enter__.return_value
                response.geturl.return_value = url
                response.read.return_value = (manifest.parent / name).read_bytes()
                assert main(["backend", "install", family]) == 0
                download.assert_called_once_with(url, timeout=60)
    go = work / "go"
    for module in ("api", "rates"):
        (go / module).mkdir(parents=True)
        (go / module / "go.mod").write_text(f"module example.org/{module}\n\ngo 1.24.0\n")
    (go / "go.work").write_text("go 1.24.0\nuse (\n ./api\n ./rates\n)\n")
    (go / "rates/rates.go").write_text(
        "package rates\nfunc Price[T any](v T) T { return v }\n"
        "func Other[T any](v T) T { return v }\n"
    )
    cs = work / "csharp"
    for project in ("Library", "Api"):
        (cs / project).mkdir(parents=True)
        reference = (
            '<ItemGroup><ProjectReference Include="../Library/Library.csproj" /></ItemGroup>'
            if project == "Api"
            else ""
        )
        (cs / project / f"{project}.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            f"<TargetFramework>net11.0</TargetFramework></PropertyGroup>{reference}</Project>"
        )
    (cs / "Library/Library.cs").write_text(
        "public class Library {\npublic static int Price() => 7;\n"
        "public static int Other() => 8; }\n"
    )
    subprocess.run(
        ["dotnet", "restore", "Api/Api.csproj", "--source", str(cs), "-p:NuGetAudit=false"],
        cwd=cs,
        check=True,
    )
    for root in (go, cs):
        if session_only:
            os.environ["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
        else:
            assert main(["trust", str(root)]) == 0
        for restart in (False, True):
            asyncio.run(check(root, root.name, restart=restart))
        if session_only:
            del os.environ["SYNAPSE_TRUSTED_WORKSPACE"]
        else:
            assert main(["trust", "revoke", str(root)]) == 0
        asyncio.run(check(root, root.name, restart=True, revoked=True))


if __name__ == "__main__":
    with TemporaryDirectory(prefix="helper smoke ") as directory:
        smoke(
            Path(directory).resolve(),
            Path(sys.argv[1]).resolve(),
            Path(sys.argv[2]),
            session_only=sys.argv[3:] == ["--session-only"],
        )
