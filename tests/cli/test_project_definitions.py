"""Opt-in stdio checks with external project tools staged as in the installation guide."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Awaitable, Callable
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
            "class App { static int start() => leaf();\nstatic int leaf() => 7;\n"
            "static int pick(int n) => n;\nstatic int pick(string n) => 0;\n"
            "static int quote() => /* café */ pick(7);\n"
            'static int pair() => /* café */ pick(1) + pick("x"); }\n',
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
            "Api/Mixed.cs",
            "class Api { static int start() => Library.leaf(); }\n",
            ("roslyn", "pyright"),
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
            "app/src/lib.rs",
            "pub fn start() -> i32 { rates::leaf() }\n",
            ("bin", "scip", "pyright"),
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
    helper = os.getenv("SYNAPSE_TEST_GO_HELPER")
    if file == "Api/Mixed.cs" and not helper:
        pytest.skip("Set SYNAPSE_TEST_GO_HELPER for Go and C#")
    rust_package = tmp_path.resolve() / "rust-tools"
    for folder in folders:
        if folder == "pyright":
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-m",
                    "synapse",
                    "backend",
                    "install",
                    "python",
                    "--package",
                    str((Path(tools) / folder).resolve()),
                ],
                cwd=tmp_path,
                check=True,
                timeout=60,
            )
        else:
            target = rust_package if language == "rust" else data_root()
            shutil.copytree(Path(tools) / folder, target / folder)
    if language == "rust":
        if (Path(tools) / "lib").is_dir():
            shutil.copytree(Path(tools) / "lib", rust_package / "lib")
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "synapse",
                "backend",
                "install",
                "rust",
                "--package",
                str(rust_package),
            ],
            cwd=tmp_path,
            check=True,
            timeout=60,
        )
    root = tmp_path.resolve() / "project"
    source = root / file
    source.parent.mkdir(parents=True)
    source.write_text(body)
    destination = source
    flags: list[str] = []
    if "pyright" in folders:
        (root / "pyrightconfig.json").write_text(
            json.dumps({"pythonVersion": f"{sys.version_info.major}.{sys.version_info.minor}"})
        )
    if language == "csharp":
        project = (
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            "<TargetFramework>net11.0</TargetFramework></PropertyGroup></Project>"
        )
        entry = "Api/Api.csproj" if file.startswith("Api/") else "App.csproj"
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
            if file.startswith("Api/"):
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
    elif language == "rust":
        if file == "app/src/lib.rs":
            compiler = os.getenv("SYNAPSE_TEST_TYPESCRIPT")
            if not compiler:
                pytest.skip("Set SYNAPSE_TEST_TYPESCRIPT for Rust and TypeScript")
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-m",
                    "synapse",
                    "backend",
                    "install",
                    "typescript",
                    "--package",
                    compiler,
                ],
                check=True,
                timeout=60,
                cwd=tmp_path,
            )
            (root / "tsconfig.json").write_text('{"files":["web.ts"]}')
            web = "export function render() { return label(); }"
            (root / "web.ts").write_text(web + "\nfunction label() { return 7; }\n")
            (root / "Cargo.toml").write_text('[workspace]\nmembers=["app","rates"]\nresolver="2"\n')
            destination = root / "rates/src/lib.rs"
            destination.parent.mkdir(parents=True)
            destination.write_text("// library\npub fn leaf() -> i32 { 7 }\n")
            for name in ("app", "rates"):
                dependencies = '[dependencies]\nrates={path="../rates"}\n' if name == "app" else ""
                (root / name / "Cargo.toml").write_text(
                    f'[package]\nname="{name}"\nversion="0.1.0"\nedition="2021"\n' + dependencies
                )
        else:
            (root / "Cargo.toml").write_text(
                '[package]\nname="parcel"\nversion="0.1.0"\nedition="2021"\n'
            )
        subprocess.run(
            ["cargo", "generate-lockfile", "--offline"], cwd=root, check=True, timeout=30
        )

    if file == "Api/Mixed.cs":
        assert helper
        (data_root() / "bin").mkdir()
        shutil.copy2(helper, data_root() / "bin/synapse-go")
        flags.extend(["--approve-manifest", "go.mod"])
        (root / "go.mod").write_text("module example.org/parcel\n\ngo 1.24.0\n")
        (root / "parcel.go").write_text(
            "package parcel\nfunc GoStart() int { return GoLeaf() }\n"
            "func GoLeaf() int { return 7 }\n"
        )
    if file in ("Api/Mixed.cs", "app/src/lib.rs"):
        (root / "billing.py").write_text("def bill(): return price()\ndef price(): return 7\n")

    command = sys.executable
    server_args = ["-m", "synapse", "serve", "--workspace", str(root), *flags]
    if file in ("Api/Api.cs", "app/src/lib.rs"):
        config = subprocess.check_output(
            [
                sys.executable,
                "-I",
                "-m",
                "synapse",
                "backend",
                "list",
                *(["csharp", "--project", "Api/Api.csproj"] if file == "Api/Api.cs" else []),
                "--workspace",
                str(root),
                "--mcp-config",
                "claude-code",
            ],
            cwd=tmp_path,
            timeout=30,
        )
        entry = json.loads(config)["mcpServers"]["synapse"]
        command, server_args = entry["command"], entry["args"]
        if file == "Api/Api.cs":
            assert server_args[-4:] == ["--workspace", str(root), *flags]

    async def replay(missing: str | None = None) -> None:
        params = StdioServerParameters(
            command=command,
            args=["-I", *server_args],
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

            terms = ["start", "leaf"]
            if file == "App.cs":
                terms.extend(["quote", "pair"])
            if file == "app/src/lib.rs":
                terms.extend(["render", "label", "bill", "price"])
            elif file == "Api/Mixed.cs":
                terms.extend(["GoStart", "GoLeaf", "bill", "price"])
            page = await call("synapse_orient", terms=terms)
            fields = page["match_fields"]
            handles = {row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]}
            if file == "app/src/lib.rs":
                await _check_projects(root, call, handles, body, web, missing)
                return
            if file == "Api/Mixed.cs":
                await _check_projects(root, call, handles, body, None, None)
                return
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
            if file == "App.cs":

                async def overload(line: int) -> None:
                    async with asyncio.timeout(45):
                        while True:
                            page = await call("synapse_inspect", symbols=[handles["quote"]])
                            if "published_calls" in page:
                                break
                            await asyncio.sleep(0.1)
                    (verified,) = page["published_calls"]
                    assert verified["provider"] == "Roslyn" and verified["line"] == line
                    assert verified["use"] == [5, body.splitlines()[4].encode().index(b"pick") + 1]
                    assert page["symbols"][0]["callees"][0][4][0][2] == "ambiguous"
                    window = await call("synapse_inspect", symbols=[handles["quote"]], line=5)
                    (site,) = window["window"]["calls"]
                    assert site == {"name": "pick", "column": verified["use"][1]}
                    destination = await call(
                        "synapse_inspect",
                        symbols=[handles["quote"]],
                        mode="definition",
                        line=5,
                        column=site["column"],
                    )
                    assert destination["definition"]["line"] == line
                    shell = subprocess.run(
                        [
                            sys.executable,
                            "-I",
                            "-m",
                            "synapse",
                            "inspect",
                            handles["quote"],
                            "--workspace",
                            str(root),
                            "--definition",
                            f"5:{site['column']}",
                            "--json",
                        ],
                        cwd=tmp_path,
                        env=params.env,
                        capture_output=True,
                        check=True,
                        timeout=45,
                    )
                    assert not shell.stderr and len(shell.stdout.splitlines()) == 1
                    actual = json.loads(shell.stdout)
                    expected = destination["definition"].copy()
                    expected["handle"] = expected.pop("h")
                    assert actual["definition"] == expected
                    assert actual["coverage"] == destination["coverage"]

                await overload(3)
                async with asyncio.timeout(45):
                    while True:
                        page = await call("synapse_inspect", symbols=[handles["pair"]])
                        if "call_sites" in page:
                            break
                        await asyncio.sleep(0.1)
                first, second = page["call_sites"]
                for choice, expected in ((first, 3), (second, 4)):
                    result = await call("synapse_inspect", symbols=[choice["id"]])
                    assert result["definition"]["line"] == expected
                source.write_text(body.replace("pick(7)", 'pick("a")'))
                await overload(4)
                stale = await call("synapse_inspect", symbols=[second["id"]])
                assert stale["definition_rejected"] == "stale" and "definition" not in stale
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
        if file == "app/src/lib.rs":
            for provider_name, directory in (
                ("rust-analyzer", "managed/rust"),
                ("TypeScript", "managed/typescript"),
            ):
                staged = data_root() / directory
                hidden = staged.rename(tmp_path / "disabled")
                try:
                    asyncio.run(replay(provider_name))
                finally:
                    hidden.rename(staged)
        asyncio.run(replay())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


async def _check_projects(
    root: Path,
    call: Callable[..., Awaitable[dict[str, Any]]],
    handles: dict[str, str],
    body: str,
    web: str | None,
    missing: str | None,
) -> None:
    async def verify(
        keys: list[str],
        provider: str,
        column: int,
        target: str,
        line: int,
        *,
        restored: bool = False,
    ) -> None:
        # A previous failure can remain visible until the monitor observes the restored file.
        previous_failure = restored
        while True:
            path = await call("synapse_inspect", symbols=keys, mode="path")
            reason = path["coverage"].get("reason")
            if reason == "pending" or path["status"] == "stale":
                previous_failure = False
            elif not (previous_failure and reason == "analysis-failed"):
                break
            assert "hops" not in path, path
            await asyncio.sleep(0.1)
        hit = await call(
            "synapse_inspect", symbols=keys[:1], mode="definition", line=line, column=column
        )
        if provider == missing:
            assert path["status"] == "unavailable" and "hops" not in path, path
            assert hit.get("definition_rejected") == "unavailable" and "definition" not in hit, hit
            plain = await call("synapse_inspect", symbols=keys[:1])
            assert plain["symbols"][0]["src"]["text"]
            return
        assert path["status"] == "found" and path["coverage"]["provider"] == provider, path
        assert path["coverage"]["scope"] == "verified-backend-calls"
        assert [node["h"] for node in path["nodes"]] == keys
        assert hit["definition"]["provider"] == provider and hit["definition"]["h"] == keys[1]
        assert hit["definition"]["file"] == target and hit["definition"]["line"] == line + 1

    start = [handles["start"], handles["leaf"]]
    if web is None:
        first = (start, "Roslyn", body.index("leaf") + 1, "Library/Library.cs", 1)
        second = ([handles["GoStart"], handles["GoLeaf"]], "go/packages", 29, "parcel.go", 2)
        checks = [("Api/Api.csproj", first, second), ("go.mod", second, first)]
    else:
        first = (start, "rust-analyzer", body.index("leaf") + 1, "rates/src/lib.rs", 1)
        second = (
            [handles["render"], handles["label"]],
            "TypeScript",
            web.index("label") + 1,
            "web.ts",
            1,
        )
        checks = [
            ("app/Cargo.toml", first, second),
            ("tsconfig.json", second, first),
            ("Cargo.lock", first, second),
        ]
    await verify(*first)
    await verify(*second)
    billing = [handles["bill"], handles["price"]]
    if web is None:
        path = await call("synapse_inspect", symbols=billing, mode="path")
        assert (
            path["status"] == "found" and path["coverage"]["scope"] == "indexed-exact-scoped-calls"
        ), path
        assert "provider" not in path["coverage"]
        hit = await call(
            "synapse_inspect", symbols=billing[:1], mode="definition", line=1, column=20
        )
        assert hit.get("definition_rejected") == "unavailable" and "definition" not in hit, hit
    else:
        await verify(billing, "Pyright", 20, "billing.py", 1)
    mixed = await call("synapse_inspect", symbols=[start[0], second[0][1]], mode="path")
    assert mixed["status"] == "unavailable"
    if missing:
        return

    for manifest, affected, other in checks:
        keys, _, column, _, line = affected
        file = root / manifest
        original = file.read_bytes()
        if manifest == "Cargo.lock":
            file.unlink()
        else:
            file.write_text("invalid manifest")
        while True:
            miss = await call(
                "synapse_inspect", symbols=keys[:1], mode="definition", line=line, column=column
            )
            assert "definition" not in miss, miss
            if miss.get("definition_rejected") not in {"pending", "stale"}:
                break
            await asyncio.sleep(0.1)
        assert miss["definition_rejected"] == "analysis-failed", miss
        assert (await call("synapse_inspect", symbols=keys, mode="path"))["status"] != "found"
        await verify(*other)
        file.write_bytes(original)
        await verify(*affected, restored=True)
