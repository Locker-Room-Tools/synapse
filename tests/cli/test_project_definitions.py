"""Opt-in stdio checks with external project tools staged as in the installation guide."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

from synapse.core.watch import wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_root


@pytest.mark.slow
@pytest.mark.parametrize(
    ("language", "provider", "file", "body", "folders"),
    [
        (
            "python",
            "Pyright",
            "app.py",
            "def start(): return leaf()\ndef leaf(): return 7\n",
            ("pyright",),
        ),
        (
            "csharp",
            "Roslyn",
            "App.cs",
            "class App { static int start() => leaf();\nstatic int leaf() => 7; }\n",
            ("roslyn",),
        ),
        (
            "csharp",
            "Roslyn",
            "Api.cs",
            "class Api { static int start() => Library.leaf(); }\n",
            ("roslyn",),
        ),
        (
            "csharp",
            "Roslyn",
            "Api/Api.cs",
            "class Api { static int start() => Library.leaf(); }\n",
            ("roslyn",),
        ),
        (
            "csharp",
            "Roslyn",
            "External.cs",
            "class Api { static int start() => Library.leaf(); }\n",
            ("roslyn",),
        ),
        (
            "rust",
            "rust-analyzer",
            "src/lib.rs",
            "pub fn start() -> i32 { leaf() }\nfn leaf() -> i32 { 7 }\n",
            ("bin", "scip"),
        ),
    ],
)
def test_project_definition(
    tmp_path: Path, language: str, provider: str, file: str, body: str, folders: tuple[str, ...]
) -> None:
    tools = os.getenv("SYNAPSE_TEST_PROJECT_TOOLS")
    if not tools:
        pytest.skip("Set SYNAPSE_TEST_PROJECT_TOOLS to staged Pyright, Roslyn and Rust tools")
    for folder in folders:
        shutil.copytree(Path(tools) / folder, data_root() / folder)
    if language == "rust" and (Path(tools) / "lib").is_dir():
        shutil.copytree(Path(tools) / "lib", data_root() / "lib")
    root = tmp_path.resolve() / "project"
    source = root / file
    source.parent.mkdir(parents=True)
    source.write_text(body)
    destination = source
    flags: list[str] = []
    if language == "python":
        (root / "pyrightconfig.json").write_text(
            json.dumps({"pythonVersion": f"{sys.version_info.major}.{sys.version_info.minor}"})
        )
    elif language == "csharp":
        project = (
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            "<TargetFramework>net11.0</TargetFramework></PropertyGroup></Project>"
        )
        entry = "Api/Api.csproj" if file == "Api/Api.cs" else "App.csproj"
        restore_target = entry
        if file != "App.cs":
            restore_target = "App.slnx"
            (root / restore_target).write_text(
                f'<Solution><Project Path="{entry}" />'
                '<Project Path="Library/Library.csproj" /></Solution>'
            )
            library = root / "Library"
            library.mkdir()
            if file == "External.cs":
                # A same-named method in a different type cannot replace the linked target.
                (root / "Decoy.cs").write_text("class Decoy { public static int leaf() => 5; }")
                destination = root.parent / "Outside.cs"
                (library / "Library.csproj").write_text(
                    project.replace(
                        "</Project>",
                        '<ItemGroup><Compile Include="../../Outside.cs" Link="Outside.cs" />'
                        "</ItemGroup></Project>",
                    )
                )
            else:
                (library / "Library.csproj").write_text(project)
                destination = library / "Library.cs"
            destination.write_text("public class Library {\npublic static int leaf() => 7; }\n")
            if file == "Api/Api.cs":
                flags = ["--approve-manifest", entry]
                reference = '<ProjectReference Include="../Library/Library.csproj" />'
            else:
                reference = (
                    '<Compile Remove="Library/**/*.cs" />'
                    '<ProjectReference Include="Library/Library.csproj" />'
                )
            project = project.replace("</Project>", f"<ItemGroup>{reference}</ItemGroup></Project>")
        (root / entry).write_text(project)
        subprocess.run(
            ["dotnet", "restore", restore_target, "--source", str(root), "-p:NuGetAudit=false"],
            cwd=root,
            check=True,
            timeout=60,
        )
    else:
        (root / "Cargo.toml").write_text(
            '[package]\nname="parcel"\nversion="0.1.0"\nedition="2021"\n'
        )
        subprocess.run(
            ["cargo", "generate-lockfile", "--offline"], cwd=root, check=True, timeout=30
        )

    async def replay() -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-m", "synapse", "serve", "--workspace", str(root), *flags],
            env=dict(
                os.environ,
                _SYNAPSE_PROBE="1",
                SYNAPSE_TRUSTED_WORKSPACE=str(root),
                SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            ),
            cwd=tmp_path,
        )
        async with (
            asyncio.timeout(90),
            stdio_client(params) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                answer = await client.call_tool(tool, kwargs)
                assert not answer.isError, answer
                (part,) = answer.content
                assert isinstance(part, TextContent)
                return dict(json.loads(part.text))

            page = await call("synapse_orient", terms=["start", "leaf"])
            fields = page["match_fields"]
            handles = {row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]}
            args = dict(
                symbols=[handles["start"]], mode="definition", line=1, column=body.index("leaf") + 1
            )
            while (hit := await call("synapse_inspect", **args)).get(
                "definition_rejected"
            ) == "pending":
                await asyncio.sleep(0.1)
            assert hit["coverage"]["scope"] == f"saved-{language}-definition"
            if file == "External.cs":
                assert "leaf" in handles
                assert hit.get("definition_rejected") == "analysis-failed", hit
                assert "definition" not in hit and "Outside.cs" not in json.dumps(hit)
                return
            assert "definition" in hit, hit
            target = hit["definition"]
            assert target["provider"] == provider and target["h"] == handles["leaf"]
            assert target["file"] == destination.relative_to(root).as_posix()
            assert target["line"] == 2
            if destination != source:
                path = await call(
                    "synapse_inspect", symbols=[handles["start"], handles["leaf"]], mode="path"
                )
                assert path["status"] == "found" and path["coverage"]["provider"] == provider, path
                assert path["coverage"]["scope"] == "verified-backend-calls"
                assert [node["h"] for node in path["nodes"]] == [handles["start"], handles["leaf"]]
                if flags:
                    manifest = root / flags[1]
                    assert reference in manifest.read_text()
                    manifest.write_text(project.replace(reference, ""))
                else:
                    destination.write_text(destination.read_text().replace("leaf", "other"))
            else:
                source.write_text(body.replace("leaf()", "0", 1))
            miss = await call("synapse_inspect", **args)
            assert "definition_rejected" in miss and "definition" not in miss, miss

    try:
        asyncio.run(replay())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
