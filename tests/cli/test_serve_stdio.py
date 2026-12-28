"""Opt-in replay with the actual CLI and externally staged Go and TypeScript tools."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

from synapse.core.watch import project_workspace, wait_for_watch_to_stop
from synapse.core.watch.supervisor import request_watch_stop
from synapse.core.workspace import data_root


def _install_typescript(tmp_path: Path, compiler: str, slot: str = "v1") -> Path:
    output = subprocess.check_output(
        [
            sys.executable,
            "-I",
            "-m",
            "synapse",
            "backend",
            "install",
            "typescript",
            "--package",
            str(Path(compiler).resolve(strict=True)),
        ],
        cwd=tmp_path,
        text=True,
        timeout=60,
    )
    ts_helper = Path(output.strip())
    assert ts_helper == data_root() / f"managed/typescript/{slot}/typescript/calls.cjs"
    return ts_helper


@pytest.mark.slow
def test_approved_pair_over_stdio(tmp_path: Path) -> None:
    helper = os.getenv("SYNAPSE_TEST_GO_HELPER")
    compiler = os.getenv("SYNAPSE_TEST_TYPESCRIPT")
    if not helper or not compiler:
        pytest.skip("Set SYNAPSE_TEST_GO_HELPER and SYNAPSE_TEST_TYPESCRIPT for live verification")
    data = data_root()
    (data / "bin").mkdir(parents=True)
    shutil.copy2(helper, data / "bin/synapse-go")
    ts_helper = _install_typescript(tmp_path, compiler)
    root = tmp_path.resolve() / "mixed workspace"
    root.mkdir()
    (root / "go.mod").write_text("module example.org/parcel\n\ngo 1.24.0\n")
    (root / "parcel.go").write_text(
        "package parcel\nfunc GoStart() int { return GoLeaf() }\nfunc GoLeaf() int { return 7 }\n"
    )
    (root / "tsconfig.json").write_text(
        '{"compilerOptions":{"types":[],"jsx":"preserve","allowJs":true,"checkJs":true},'
        '"files":["ship.ts","ui.tsx","entry.js"]}'
    )
    (root / "ui.tsx").write_text(
        "export function UiStart() { return UiLeaf() }\nexport function UiLeaf() { return 9 }\n"
    )
    (root / "ship.ts").write_text(
        "export function tsStart(x: A | B) { { const tsArrow = () => 0; tsArrow(); } "
        "const a = new A(); const b = new B(); a.fee(); b.fee(); x.fee(); "
        "return tsArrow() + tsLeaf() }\n"
        "export function tsLeaf() { return 7 }\nexport const tsArrow = () => 3;\n"
        "class A { fee() { return 1 } }\nclass B { fee() { return 2 } }\n"
    )
    (root / "entry.js").write_text(
        'import { jsLeaf, jsArrow } from "./leaf.js";\n'
        "export function jsStart() { { const jsArrow = () => 0; jsArrow(); } "
        "const j = new J(); j.fee(); return jsArrow() + jsLeaf() }\n"
        "class J { fee() { return 3 } }\n"
    )
    (root / "leaf.js").write_text(
        "export function jsLeaf() { return 11 }\nexport const jsArrow = () => 5;\n"
    )
    names = ["GoStart", "GoLeaf", "tsStart", "tsLeaf", "UiStart", "UiLeaf", "jsStart", "jsLeaf"]

    preview = subprocess.check_output(
        [
            sys.executable,
            "-I",
            "-m",
            "synapse",
            "backend",
            "list",
            "--workspace",
            str(root),
            "--mcp-config",
            "codex",
        ],
        cwd=tmp_path,
        timeout=30,
    )
    entry = tomllib.loads(preview.decode())["mcp_servers"]["synapse"]
    assert "env" not in entry
    baseline: dict[str, dict[str, Any]] = {}

    async def session(grant: Path | None, approve: bool, missing: str | None = None) -> None:
        env = dict(os.environ, _SYNAPSE_PROBE="1", SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        env.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
        if grant:
            env["SYNAPSE_TRUSTED_WORKSPACE"] = str(grant)
        args = entry["args"] if approve else ["-m", "synapse", "serve", "--workspace", str(root)]
        params = StdioServerParameters(
            command=entry["command"], args=["-I", *args], env=env, cwd=tmp_path
        )
        log = tmp_path / "stderr.log"
        with log.open("w") as errlog:
            async with (
                stdio_client(params, errlog=errlog) as streams,
                ClientSession(*streams) as client,
            ):
                await check(client, grant, approve, missing)
        warnings = log.read_text()
        if grant != root and approve:
            assert "Check SYNAPSE_TRUSTED_WORKSPACE" in warnings
        elif missing:
            languages = "go" if missing == "go/packages" else "javascript, tsx, typescript"
            assert f"Verified paths unavailable for {languages} in this server" in warnings
        else:
            assert "Verified paths unavailable" not in warnings

    async def check(
        client: ClientSession, grant: Path | None, approve: bool, missing: str | None
    ) -> None:
        await client.initialize()
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert set(tools) == {"synapse_orient", "synapse_inspect"}

        async def call(tool: str, **kwargs: object) -> dict[str, Any]:
            reply = await client.call_tool(tool, kwargs)
            assert not reply.isError
            (item,) = reply.content
            assert isinstance(item, TextContent)
            assert len(item.text) <= (3200 if tool == "synapse_orient" else 9600)
            result: dict[str, Any] = json.loads(item.text)
            return result

        page = await call("synapse_orient", terms=names)
        fields = page["match_fields"]
        handles = {row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]}
        go = [handles[n] for n in names[:2]]
        ts = [handles[n] for n in names[2:4]]
        ui = [handles[n] for n in names[4:6]]
        js = [handles[n] for n in names[6:]]
        modes = json.dumps(tools["synapse_inspect"].inputSchema["properties"]["mode"])
        assert ('"definition"' in modes) == (approve and grant == root)
        cases = (
            (go, "go/packages", "parcel.go", 2, "GoLeaf"),
            (ts, "TypeScript", "ship.ts", 1, "tsLeaf"),
            (ui, "TypeScript", "ui.tsx", 1, "UiLeaf"),
            (js, "TypeScript", "entry.js", 2, "jsLeaf"),
        )
        for keys, provider, file, line, name in cases:
            while True:
                path = await call("synapse_inspect", symbols=keys, mode="path", focus="source")
                coverage = path["coverage"]
                if not approve or grant != root:
                    assert coverage["scope"] == "indexed-exact-scoped-calls"
                    if approve:
                        assert path == baseline[file]
                    else:
                        baseline[file] = path
                    break
                assert coverage["scope"] == "verified-backend-calls"
                if provider == missing:
                    assert path["status"] == "unavailable", path
                    assert not {"nodes", "hops", "src"}.intersection(path)
                    break
                if path["status"] == "found":
                    assert coverage["provider"] == provider and path["src"]
                    assert [node["h"] for node in path["nodes"]] == keys
                    assert [hop["res"] for hop in path["hops"]] == ["backend"]
                    break
                assert coverage.get("reason") == "pending" or path["status"] == "stale", path
                await asyncio.sleep(0.1)
            if approve and grant == root:
                column = (root / file).read_bytes().splitlines()[line - 1].index(name.encode()) + 1
                args = dict(symbols=keys[:1], mode="definition", line=line)
                hit = await call("synapse_inspect", **args, column=column)
                if provider == missing:
                    assert hit["definition_rejected"] == "unavailable", hit
                    continue
                assert (
                    hit["definition"]["h"] == keys[1] and hit["definition"]["provider"] == provider
                ), hit
                assert hit["definition"]["file"] == ("leaf.js" if keys == js else file)
                shifted = await call("synapse_inspect", **args, column=column + 1)
                assert shifted["definition_rejected"] == "no-evidence"
        if approve and grant == root:
            for keys in ([go[0], ts[1]], [go[0], ts[0], go[1]]):
                mixed = await call("synapse_inspect", symbols=keys, mode="path")
                assert mixed["status"] == "unavailable"
                assert not {"nodes", "hops", "src"}.intersection(mixed)

        if approve and grant == root and not missing:
            for caller, file, line, name, target, declaration_line in (
                (ts[0], "ship.ts", 1, "tsArrow", "ship.ts", 3),
                (js[0], "entry.js", 2, "jsArrow", "leaf.js", 2),
            ):
                raw_line = (root / file).read_bytes().splitlines()[line - 1]
                token = name.encode() + b"()"
                query = dict(symbols=[caller], mode="definition", line=line)
                found = await call("synapse_inspect", **query, column=raw_line.rindex(token) + 1)
                assert "definition" in found, found
                definition = found["definition"]
                assert definition["provider"] == "TypeScript"
                assert (definition["file"], definition["line"]) == (target, declaration_line)
                assert f"const {name} = () =>" in definition["source"]
                shadow = await call("synapse_inspect", **query, column=raw_line.index(token) + 1)
                assert shadow["definition_rejected"] == "no-evidence", shadow

            for caller, file, line, receiver, expected, value in (
                (ts[0], "ship.ts", 1, "a", 4, 1),
                (ts[0], "ship.ts", 1, "b", 5, 2),
                (js[0], "entry.js", 2, "j", 3, 3),
            ):
                raw_line = (root / file).read_bytes().splitlines()[line - 1]
                column = raw_line.index(f"{receiver}.fee()".encode()) + 3
                method = await call(
                    "synapse_inspect", symbols=[caller], mode="definition", line=line, column=column
                )
                assert "definition" in method, method
                target_method = method["definition"]
                assert target_method["role"] == "declaration"
                assert (target_method["file"], target_method["line"]) == (file, expected)
                assert f"return {value}" in target_method["source"]
                path = await call(
                    "synapse_inspect", symbols=[caller, target_method["h"]], mode="path"
                )
                assert path["status"] != "found" and not path.get("hops"), path

            union = await call(
                "synapse_inspect",
                symbols=[ts[0]],
                mode="definition",
                line=1,
                column=(root / "ship.ts").read_bytes().splitlines()[0].index(b"x.fee") + 3,
            )
            assert union["definition_rejected"] == "no-evidence", union

            for keys, _, file, line, name in cases:
                source = root / file
                raw = source.read_bytes()
                column = raw.splitlines()[line - 1].index(name.encode()) + 1
                source.write_bytes(raw.replace(name.encode() + b"()", b"0", 1))
                try:
                    stale = await call(
                        "synapse_inspect",
                        symbols=keys[:1],
                        mode="definition",
                        line=line,
                        column=column,
                    )
                    assert "definition_rejected" in stale and "definition" not in stale, stale
                finally:
                    source.write_bytes(raw)

    async def replay() -> None:
        async with asyncio.timeout(60):
            await session(root, False)
            await session(root, True)
            await session(None, True)
            await session(root.parent, True)
            (data / "bin/synapse-go").unlink()
            await session(root, True, "go/packages")
            shutil.copy2(helper, data / "bin/synapse-go")
            config = root / "tsconfig.json"
            original = config.read_text()
            config.write_text(original.replace('"checkJs":true', '"checkJs":false'))
            await session(root, True, "TypeScript")
            config.write_text(original)
            leaf = root / "leaf.js"
            checked = leaf.read_text()
            leaf.write_text("// @ts-nocheck\n" + checked)
            await session(root, True, "TypeScript")
            leaf.write_text(checked)
            ts_helper.unlink()
            await session(root, True, "TypeScript")

    try:
        asyncio.run(replay())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


@pytest.mark.slow
def test_explicit_java_over_stdio(tmp_path: Path) -> None:
    if not os.getenv("SYNAPSE_TEST_JDK_BIN"):
        pytest.skip("requires a trusted local JDK")
    jdk = Path(os.environ["SYNAPSE_TEST_JDK_BIN"]).resolve(strict=True)
    work = tmp_path.resolve()
    root = work / "project"
    (root / "src/nested").mkdir(parents=True)
    (root / "Other.java").write_text("class Other { static int outside() { return 0; } }\n")
    (root / "src/App.java").write_text(
        "class App {\n  int quote(byte n) { return Fees.pick(n); }\n}\n"
    )
    (root / "src/nested/Fees.java").write_text(
        "class Fees {\n  static int pick(Byte n) { return 22; }\n"
        "  static int pick(int n) { return 11; }\n}\n"
    )
    output = subprocess.check_output(
        [sys.executable, "-I", "-m", "synapse", "backend", "install", "java"],
        text=True,
        timeout=60,
        cwd=work,
        env=dict(os.environ, JAVA_HOME=str(jdk.parent), JDK_JAVAC_OPTIONS="--invalid"),
    )
    helper = Path(output.strip())
    assert helper == data_root() / "backends/java/SynapseJavac.class"
    assert helper.is_file()

    async def session(grant: bool, tools: Path, *, directory: bool = True) -> None:
        env = dict(os.environ, _SYNAPSE_PROBE="1", SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        env.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
        if grant:
            env["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
        args = [
            "-I",
            "-m",
            "synapse",
            "serve",
            "--workspace",
            str(root),
        ]
        env["JAVA_HOME"] = str(jdk.parent)
        if tools != helper or not directory:
            args.extend(["--java-executable", str(jdk / "java"), "--java-helper", str(tools)])
        if directory:
            args.extend(["--java-source-dir", "src"])
        else:
            args.extend(["--java-source", "src/App.java", "--java-source", "src/nested/Fees.java"])
        params = StdioServerParameters(command=sys.executable, args=args, env=env, cwd=work)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            assert {t.name for t in (await client.list_tools()).tools} == {
                "synapse_orient",
                "synapse_inspect",
            }

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                reply = await client.call_tool(tool, kwargs)
                assert not reply.isError
                (block,) = reply.content
                assert isinstance(block, TextContent)
                page: dict[str, Any] = json.loads(block.text)
                return page

            page = await call("synapse_orient", terms=["quote", "pick", "outside"])
            fields = page["match_fields"]
            handles = {
                (r[fields.index("n")], r[fields.index("l")]): r[fields.index("h")]
                for r in page["matches"]
            }
            inspect = next(
                t for t in (await client.list_tools()).tools if t.name == "synapse_inspect"
            )
            modes = json.dumps(inspect.inputSchema["properties"]["mode"])
            assert ('"definition"' in modes) == (grant and tools == helper)
            caller = handles["quote", 2]
            target = handles["pick", 3]
            source_page = await call("synapse_inspect", symbols=[caller], focus="source")
            assert "Fees.pick(n)" in source_page["symbols"][0]["src"]["text"]
            compact = await call("synapse_inspect", symbols=[caller], mode="compact")
            assert compact["coverage"]["scope"] == "compact-one-hop"
            assert compact["symbols"][0]["src"] == source_page["symbols"][0]["src"]
            while True:
                result = await call("synapse_inspect", symbols=[caller, target], mode="path")
                coverage = result["coverage"]
                if not grant or tools != helper:
                    assert coverage["scope"] == "indexed-exact-scoped-calls"
                    assert "provider" not in coverage
                    return
                assert coverage["scope"] == "verified-backend-calls"
                if coverage.get("reason") != "pending":
                    break
                await asyncio.sleep(0.05)
            assert result["status"] == "found" and coverage["provider"] == "javac", result
            assert [node["h"] for node in result["nodes"]] == [caller, target]
            (hop,) = result["hops"]
            assert hop["res"] == "backend" and hop["use"] == "invocation"
            lookup = await call(
                "synapse_inspect", symbols=[caller], mode="definition", line=2, column=35
            )
            assert lookup["coverage"] == {"scope": "saved-java-definition", "exhaustive": False}
            hit = lookup["definition"]
            assert hit["h"] == target and hit["provider"] == "javac" and hit["role"] == "call"
            assert hit["line"] == 3 and "pick(int n)" in hit["source"]
            miss = await call(
                "synapse_inspect", symbols=[caller], mode="definition", line=2, column=36
            )
            assert "definition" not in miss and miss["definition_rejected"] == "no-evidence"
            wrong = await call("synapse_inspect", symbols=[caller, handles["pick", 2]], mode="path")
            assert wrong["status"] == "not-found" and "hops" not in wrong
            outside = await call(
                "synapse_inspect", symbols=[caller, handles["outside", 1]], mode="path"
            )
            assert outside["status"] == "outside-build" and "hops" not in outside

    async def replay() -> None:
        async with asyncio.timeout(60):
            await session(False, helper)
            await session(True, work / "missing.class")
            await session(True, helper, directory=False)
            await session(True, helper)

    try:
        asyncio.run(replay())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


@pytest.mark.slow
def test_explicit_kotlin_over_stdio(tmp_path: Path) -> None:
    from hashlib import sha256
    from zipfile import ZipFile

    if not os.getenv("SYNAPSE_TEST_KOTLIN_HOME"):
        pytest.skip("requires a trusted local Kotlin distribution and JDK")
    work = tmp_path.resolve()
    root = work / "project"
    root.mkdir()
    jdk = Path(os.environ["SYNAPSE_TEST_JDK_BIN"]).resolve(strict=True)
    env = dict(
        os.environ,
        JAVA_HOME=str(jdk.parent),
        KOTLIN_HOME=os.environ["SYNAPSE_TEST_KOTLIN_HOME"],
        _SYNAPSE_PROBE="1",
        SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
    )
    env.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
    cli = [sys.executable, "-I", "-m", "synapse"]
    plugin, pin = subprocess.check_output(
        [*cli, "backend", "install", "kotlin"], cwd=work, env=env, text=True, timeout=100
    ).splitlines()
    assert sha256(Path(plugin).read_bytes()).hexdigest() == pin
    target = root / "Rates.java"
    target.write_text(
        "package demo; public class Rates { public static int price(String s) { return 7; } }\n"
    )
    (root / "Parcel.kt").write_text("package demo\nfun quote(s: String): Int = Rates.price(s)\n")
    subprocess.run(
        [jdk / "javac", "-proc:none", "-g:none", "-d", work, target], check=True, timeout=30
    )
    jar = work / "rates.jar"
    with ZipFile(jar, "w") as archive:
        archive.write(work / "demo/Rates.class", "demo/Rates.class")
    digest = sha256(jar.read_bytes()).hexdigest()

    async def session(trusted: bool, jar_pin: str | None) -> None:
        args = [*cli[1:], "serve", "--workspace", str(root), "--kotlin-plugin", plugin, pin]
        if jar_pin is None:
            args.extend(["--kotlin-source", "Parcel.kt", "--kotlin-source", "Fees.kt"])
        else:
            args.extend(
                [
                    "--kotlin-caller",
                    "Parcel.kt",
                    "--kotlin-target",
                    target.name,
                    sha256(target.read_bytes()).hexdigest(),
                    "--kotlin-jar",
                    str(jar),
                    jar_pin,
                ]
            )
        host = env.copy()
        if trusted:
            host["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
        params = StdioServerParameters(command=sys.executable, args=args, env=host, cwd=work)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                reply = await client.call_tool(tool, kwargs)
                assert not reply.isError
                (block,) = reply.content
                assert isinstance(block, TextContent)
                page: dict[str, Any] = json.loads(block.text)
                return page

            if jar_pin is None:
                page = await call("synapse_orient", terms=["quote", "fee"])
                assert "match_fields" in page, page
                fields = page["match_fields"]
                (caller,) = [
                    row[fields.index("h")]
                    for row in page["matches"]
                    if row[fields.index("n")] == "quote"
                ]

                async def lookup(column: int) -> dict[str, Any]:
                    return await call(
                        "synapse_inspect",
                        symbols=[caller],
                        mode="definition",
                        line=2,
                        column=column,
                    )

                column = (root / "Parcel.kt").read_bytes().splitlines()[1].index(b"fee") + 1
                while (hit := await lookup(column)).get("definition_rejected") == "pending":
                    await asyncio.sleep(0.25)
                assert hit["coverage"] == {"scope": "saved-kotlin-definition", "exhaustive": False}
                assert "definition" in hit, hit
                definition = hit["definition"]
                assert definition["file"] == "Fees.kt" and definition["line"] == 3, hit
                assert definition["provider"] == "kotlinc" and "String" in definition["source"]
                assert (await lookup(column + 1))["definition_rejected"] == "no-evidence"
                (root / "Fees.kt").write_text(
                    "package demo\nfun fee(x: CharSequence): Int = 0\n"
                    "fun fee(y: Comparable<String>): Int = 1\n"
                )
                assert "definition" not in await lookup(column)
                while (miss := await lookup(column)).get("definition_rejected") == "pending":
                    await asyncio.sleep(0.25)
                assert miss.get("definition_rejected") == "analysis-failed", miss
                return
            page = await call("synapse_orient", terms=["quote", "price"])
            fields = page["match_fields"]
            handles = {row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]}
            keys = [handles["quote"], handles["price"]]
            while True:
                result = await call("synapse_inspect", symbols=keys, mode="path")
                coverage = result["coverage"]
                if not trusted or jar_pin != digest:
                    assert coverage["scope"] == "indexed-exact-scoped-calls", result
                    return
                assert coverage["scope"] == "verified-backend-calls", result
                if coverage.get("reason") != "pending":
                    break
                await asyncio.sleep(0.25)
            assert result["status"] == "found" and coverage["provider"] == "kotlinc", result
            assert [node["h"] for node in result["nodes"]] == keys
            assert [hop["res"] for hop in result["hops"]] == ["backend"]

    async def replay() -> None:
        nonlocal root
        async with asyncio.timeout(90):
            await session(False, digest)
            await session(True, "0" * 64)
            await session(True, digest)
            request_watch_stop(root)
            assert wait_for_watch_to_stop(root)
            root = work / "standalone"
            root.mkdir()
            (root / "Parcel.kt").write_text(
                "package demo\nfun quote(s: String): Int = /* 📦 */ fee(s)\n"
            )
            (root / "Fees.kt").write_text(
                "package demo\nfun fee(x: Int): Int = 1\nfun fee(s: String): Int = 2\n"
            )
            await session(True, None)

    try:
        asyncio.run(replay())
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


@pytest.mark.slow
def test_go_definition_from_plugin_cache(tmp_path: Path) -> None:
    helper = os.getenv("SYNAPSE_TEST_GO_HELPER")
    if not helper:
        pytest.skip("Set SYNAPSE_TEST_GO_HELPER for live verification")
    tools = data_root() / "bin"
    tools.mkdir(parents=True)
    shutil.copy2(helper, tools / ("synapse-go.exe" if os.name == "nt" else "synapse-go"))
    cache = tmp_path / "plugin-cache"
    cache.mkdir()
    root = tmp_path.resolve() / "project"
    root.mkdir()
    (root / "go.mod").write_text("module example.org/parcel\n\ngo 1.24.0\n")
    line = "func Total() int { return Price() }"
    (root / "parcel.go").write_text(f"package parcel\n{line}\nfunc Price() int {{ return 7 }}\n")

    async def session(*, plugin: bool, trusted: bool = True) -> dict[str, Any] | None:
        env = dict(os.environ, _SYNAPSE_PROBE="1")
        env.pop("SYNAPSE_TRUSTED_WORKSPACE", None)
        env.pop("_SYNAPSE_PLUGIN_CWD", None)
        args = ["-I", "-m", "synapse", "serve"]
        if trusted:
            env["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
        if plugin:
            env["_SYNAPSE_PLUGIN_CWD"] = "1"
        else:
            args.extend(["--workspace", str(root)])
        params = StdioServerParameters(command=sys.executable, args=args, env=env, cwd=cache)
        async with (
            asyncio.timeout(30),
            stdio_client(params) as streams,
            ClientSession(*streams) as client,
        ):
            hello = await client.initialize()
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert set(tools) == {"synapse_orient", "synapse_inspect"}
            mode = tools["synapse_inspect"].inputSchema["properties"]["mode"]
            assert ("definition" in json.dumps(mode)) == trusted
            assert ("mode=definition" in (hello.instructions or "")) == trusted
            assert "Other modes remain structural" not in (hello.instructions or "")

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                reply = await client.call_tool(tool, dict(workspace_path=str(root), **kwargs))
                assert not reply.isError, reply
                (item,) = reply.content
                assert isinstance(item, TextContent)
                return dict(json.loads(item.text))

            page = await call("synapse_orient", terms=["Total", "Price"])
            fields = page["match_fields"]
            handles = {row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]}
            caller = [handles["Total"]]
            if not trusted:
                plain = await call("synapse_inspect", symbols=caller)
                assert line in plain["symbols"][0]["src"]["text"]
                return None
            while True:
                result = await call(
                    "synapse_inspect",
                    symbols=caller,
                    mode="definition",
                    line=2,
                    column=line.index("Price") + 1,
                )
                if result.get("definition_rejected") != "pending":
                    break
                await asyncio.sleep(0.1)
            assert result["coverage"]["scope"] == "saved-go-definition"
            target = dict(result["definition"])
            assert target["h"] == handles["Price"] and target["line"] == 3
            return target

    try:
        fixed = asyncio.run(session(plugin=False))
        assert asyncio.run(session(plugin=True)) == fixed
        asyncio.run(session(plugin=True, trusted=False))
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


@pytest.mark.slow
def test_go_workspace_over_stdio(tmp_path: Path) -> None:
    helper = os.getenv("SYNAPSE_TEST_GO_HELPER")
    if not helper:
        pytest.skip("Set SYNAPSE_TEST_GO_HELPER to a workspace-capable Go helper")
    tools = data_root() / "bin"
    tools.mkdir(parents=True, exist_ok=True)
    binary = tools / ("synapse-go.exe" if os.name == "nt" else "synapse-go")
    root = tmp_path.resolve() / "project"
    for module in ("api", "rates"):
        (root / module).mkdir(parents=True)
        (root / module / "go.mod").write_text(f"module example.org/{module}\n\ngo 1.24.0\n")
    work = root / "go.work"
    initial = "go 1.24.0\nuse (\n ./api\n ./rates\n)\n"
    work.write_text(initial)
    line = "func Total() int { return rates.Price() }"
    (root / "api/order.go").write_text('package api\nimport "example.org/rates"\n' + line + "\n")
    (root / "rates/price.go").write_text("package rates\nfunc Price() int { return 7 }\n")

    async def session(*, legacy: bool) -> None:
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
                "go.work",
            ],
            env=dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root), _SYNAPSE_PROBE="1"),
            cwd=tmp_path,
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                reply = await client.call_tool(tool, kwargs)
                assert not reply.isError, reply
                (item,) = reply.content
                assert isinstance(item, TextContent)
                return dict(json.loads(item.text))

            page = await call("synapse_orient", terms=["Total", "Price"])
            fields = page["match_fields"]
            handles = {row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]}
            keys = [handles["Total"], handles["Price"]]
            if legacy:
                plain = await call("synapse_inspect", symbols=keys[:1])
                assert "rates.Price()" in plain["symbols"][0]["src"]["text"]
                path = await call("synapse_inspect", symbols=keys, mode="path")
                assert path["status"] == "unavailable" and "hops" not in path
                return
            async with asyncio.timeout(30):
                while True:
                    path = await call("synapse_inspect", symbols=keys, mode="path")
                    if path["status"] == "found":
                        break
                    assert (
                        path["coverage"].get("reason") == "pending" or path["status"] == "stale"
                    ), path
                    await asyncio.sleep(0.1)
            assert path["coverage"]["provider"] == "go/packages"
            args = dict(symbols=keys[:1], mode="definition", line=3, column=line.index("Price") + 1)
            hit = await call("synapse_inspect", **args)
            assert hit["definition"]["h"] == keys[1]
            assert hit["definition"]["file"] == "rates/price.go"
            work.write_text("go 1.24.0\nuse ./api\n")
            assert "definition_rejected" in await call("synapse_inspect", **args)
            assert (await call("synapse_inspect", symbols=keys, mode="path"))["status"] != "found"
            work.write_text(initial)
            async with asyncio.timeout(30):
                while True:
                    restored = await call("synapse_inspect", **args)
                    if "definition" in restored:
                        break
                    await asyncio.sleep(0.1)
            assert restored["definition"] == hit["definition"]
            assert not (root / "go.work.sum").exists()

    try:
        if old := os.getenv("SYNAPSE_TEST_GO_LEGACY_HELPER"):
            shutil.copy2(old, binary)
            asyncio.run(session(legacy=True))
        shutil.copy2(helper, binary)
        asyncio.run(session(legacy=False))
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


@pytest.mark.slow
def test_typescript_reference_over_stdio(tmp_path: Path) -> None:
    compiler = os.getenv("SYNAPSE_TEST_TYPESCRIPT")
    if not compiler:
        pytest.skip("Set SYNAPSE_TEST_TYPESCRIPT for live verification")
    helper = _install_typescript(tmp_path, compiler)
    root = tmp_path.resolve() / "project"
    lib = root / "lib"
    lib.mkdir(parents=True)
    config = root / "tsconfig.json"
    initial = '{"files":["main.ts"],"references":[{"path":"./lib"}]}'
    config.write_text(initial)
    (lib / "tsconfig.json").write_text(
        '{"compilerOptions":{"composite":true,"outDir":"dist"},"files":["rates.ts"]}'
    )
    (lib / "rates.ts").write_text("export function price() { return 7; }")
    line = "export function total() { return price(); }"
    (root / "main.ts").write_text('import {price} from "./lib/rates";\n' + line)

    async def session(*, legacy: bool) -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-m", "synapse", "serve", "--workspace", str(root)],
            env=dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root), _SYNAPSE_PROBE="1"),
            cwd=tmp_path,
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                reply = await client.call_tool(tool, kwargs)
                assert not reply.isError, reply
                (item,) = reply.content
                assert isinstance(item, TextContent)
                return dict(json.loads(item.text))

            page = await call("synapse_orient", terms=["total", "price"])
            fields = page["match_fields"]
            handles = {row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]}
            keys = [handles["total"], handles["price"]]
            if legacy:
                plain = await call("synapse_inspect", symbols=keys[:1])
                assert "price()" in plain["symbols"][0]["src"]["text"]
                path = await call("synapse_inspect", symbols=keys, mode="path")
                assert path["coverage"].get("provider") != "TypeScript"
                return
            args = dict(symbols=keys[:1], mode="definition", line=2, column=line.index("price") + 1)
            async with asyncio.timeout(30):
                while (hit := await call("synapse_inspect", **args)).get(
                    "definition_rejected"
                ) == "pending":
                    await asyncio.sleep(0.1)
            assert hit["definition"]["h"] == keys[1]
            assert hit["definition"]["file"] == "lib/rates.ts"
            path = await call("synapse_inspect", symbols=keys, mode="path")
            assert path["status"] == "found" and path["coverage"]["provider"] == "TypeScript"
            config.write_text('{"files":["main.ts"]}')
            assert "definition_rejected" in await call("synapse_inspect", **args)
            assert (await call("synapse_inspect", symbols=keys, mode="path"))["status"] != "found"
            assert not (lib / "dist").exists()
            dist = lib / "dist"
            dist.mkdir()
            (dist / "rates.js").write_text("export function price() { return 0; }")
            (dist / "rates.d.ts").write_text("export declare function price(): string;")
            config.write_text(initial)
            async with asyncio.timeout(30):
                while "definition" not in (restored := await call("synapse_inspect", **args)):
                    await asyncio.sleep(0.1)
            assert restored["definition"] == hit["definition"]
            (lib / "rates.ts").write_text('export function price(): number { return "bad"; }')
            async with asyncio.timeout(30):
                while True:
                    broken = await call("synapse_inspect", **args)
                    assert "definition" not in broken, broken
                    if broken.get("definition_rejected") not in {"pending", "stale"}:
                        break
                    await asyncio.sleep(0.1)
            assert broken["definition_rejected"] == "analysis-failed", broken
            assert "return 0" in (dist / "rates.js").read_text()

    try:
        if old := os.getenv("SYNAPSE_TEST_TYPESCRIPT_LEGACY_HELPER"):
            shutil.copyfile(old, helper)
            asyncio.run(session(legacy=True))
            _install_typescript(tmp_path, compiler, "v2")
            assert helper.read_bytes() == Path(old).read_bytes()
        asyncio.run(session(legacy=False))
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


@pytest.mark.slow
def test_typescript_reference_boundaries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    compiler = os.getenv("SYNAPSE_TEST_TYPESCRIPT")
    if not compiler:
        pytest.skip("Set SYNAPSE_TEST_TYPESCRIPT for live verification")
    _install_typescript(tmp_path, compiler)
    root = tmp_path.resolve() / "project"
    lib = root / "lib"
    dist = lib / "dist"
    dist.mkdir(parents=True)
    (root / "main.ts").write_text(
        'import {price} from "./lib/rates"; export const total = price();'
    )
    (lib / "rates.ts").write_text("export function price() { return 7; }")
    (dist / "rates.js").write_text("export function price() { return 0; }")
    monkeypatch.setenv("SYNAPSE_TRUSTED_WORKSPACE", str(root))
    app = {"files": ["main.ts"], "references": [{"path": "./lib"}]}
    leaf = {"compilerOptions": {"composite": True, "outDir": "dist"}, "files": ["rates.ts"]}

    def available(entry: dict[str, Any], library: dict[str, Any]) -> bool:
        (root / "tsconfig.json").write_text(json.dumps(entry))
        (lib / "tsconfig.json").write_text(json.dumps(library))
        return project_workspace(root) is not None

    assert available(app, leaf)
    assert not available(app | {"files": []}, leaf)
    assert not available(app | {"files": ["main.ts", "lib/rates.ts"]}, leaf)
    assert not available(app | {"references": [{"path": "../outside"}]}, leaf)
    assert not available(app | {"references": [{"path": "lib"}, {"path": "lib"}]}, leaf)
    assert not available(app, leaf | {"references": [{"path": ".."}]})
    assert not available(app, leaf | {"compilerOptions": {"outDir": "dist"}})
    (dist / "unrelated.js").touch()
    assert not available(app, leaf)


@pytest.mark.slow
@pytest.mark.parametrize(
    ("agent", "manifest", "ext"),
    [
        ("codex", "tsconfig.json", "ts"),
        ("claude-code", "jsconfig.json", "js"),
        ("opencode", "tsconfig.json", "js"),
    ],
)
def test_typescript_install_config_over_stdio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, agent: str, manifest: str, ext: str
) -> None:
    compiler = os.getenv("SYNAPSE_TEST_TYPESCRIPT")
    if not compiler:
        pytest.skip("Set SYNAPSE_TEST_TYPESCRIPT for live verification")
    monkeypatch.delenv("SYNAPSE_TRUSTED_WORKSPACE", raising=False)
    root = tmp_path.resolve() / "mixed project"
    root.mkdir()
    (root / "go.mod").write_text("module example.org/demo\n")
    options = {"checkJs": True, "types": []} if ext == "js" else {}
    if manifest == "tsconfig.json" and ext == "js":
        options["allowJs"] = True
    (root / manifest).write_text(json.dumps({"compilerOptions": options, "files": [f"main.{ext}"]}))
    (root / f"main.{ext}").write_text(
        "export function leaf() { return 1 }\nexport function start() { return leaf() }\n"
    )
    (root / f"other.{ext}").write_text("export function excluded() { return 2 }\n")
    cli = [sys.executable, "-I", "-m", "synapse", "backend"]
    selection = ["--workspace", str(root), "--mcp-config", agent]
    config = subprocess.check_output(
        [
            *cli,
            "install",
            "typescript",
            "--package",
            str(Path(compiler).resolve(strict=True)),
            *selection,
        ],
        cwd=tmp_path,
        text=True,
        timeout=60,
    )
    preview = subprocess.check_output(
        [*cli, "list", "javascript" if ext == "js" else "typescript", *selection],
        cwd=tmp_path,
        text=True,
        timeout=30,
    )
    assert config == preview
    assert not (data_root() / "managed/typescript/v2").exists()
    if agent == "opencode":
        command, *argv = json.loads(config)["mcp"]["synapse"]["command"]
    else:
        entry = (
            tomllib.loads(config)["mcp_servers"]
            if agent == "codex"
            else json.loads(config)["mcpServers"]
        )["synapse"]
        command, argv = entry["command"], entry["args"]
    assert argv[-2:] == ["--approve-manifest", manifest]

    async def session(trusted: bool) -> None:
        env = dict(os.environ, _SYNAPSE_PROBE="1")
        if trusted:
            env["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
        params = StdioServerParameters(command=command, args=argv, env=env, cwd=tmp_path)
        async with (
            asyncio.timeout(45),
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

            page = await call("synapse_orient", terms=["start", "leaf", "excluded"])
            fields = page["match_fields"]
            handles = {row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]}
            args = dict(symbols=[handles["start"], handles["leaf"]], mode="path")
            path = await call("synapse_inspect", **args)
            if not trusted:
                assert path["coverage"]["scope"] == "indexed-exact-scoped-calls"
                source = await call("synapse_inspect", symbols=[handles["start"]], focus="source")
                assert "return leaf()" in source["symbols"][0]["src"]["text"]
                assert path["status"] == ("found" if ext == "ts" else "not-found")
                return
            while path["status"] == "unavailable":
                await asyncio.sleep(0.1)
                path = await call("synapse_inspect", **args)
            assert path["status"] == "found", path
            assert path["coverage"]["scope"] == "verified-backend-calls"
            assert path["coverage"]["provider"] == "TypeScript"
            outside = await call(
                "synapse_inspect", symbols=[handles["start"], handles["excluded"]], mode="path"
            )
            assert outside["status"] == "outside-build"
            assert outside["coverage"]["outside_build"] == ["end"]

    try:
        asyncio.run(session(False))
        asyncio.run(session(True))
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


@pytest.mark.slow
def test_independent_go_modules_over_stdio(tmp_path: Path) -> None:
    helper = os.getenv("SYNAPSE_TEST_GO_HELPER")
    if not helper:
        pytest.skip("Set SYNAPSE_TEST_GO_HELPER for independent Go modules")
    tools = data_root() / "bin"
    tools.mkdir(parents=True, exist_ok=True)
    shutil.copy2(helper, tools / ("synapse-go.exe" if os.name == "nt" else "synapse-go"))
    root = tmp_path.resolve() / "repo"
    line = "func Total() int { return Price() }"
    for module in ("alpha", "beta"):
        directory = root / module
        directory.mkdir(parents=True)
        (directory / "go.mod").write_text(f"module example.org/{module}\n\ngo 1.24.0\n")
        (directory / "main.go").write_text(
            f"package sample\n{line}\nfunc Price() int {{ return 7 }}\n"
        )

    async def session(*modules: str) -> None:
        flags = [arg for m in modules for arg in ("--approve-manifest", f"{m}/go.mod")]
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-m", "synapse", "serve", "--workspace", str(root), *flags],
            env=dict(os.environ, SYNAPSE_TRUSTED_WORKSPACE=str(root), _SYNAPSE_PROBE="1"),
            cwd=tmp_path,
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(tool: str, **kwargs: object) -> dict[str, Any]:
                reply = await client.call_tool(tool, kwargs)
                assert not reply.isError, reply
                (item,) = reply.content
                assert isinstance(item, TextContent)
                return dict(json.loads(item.text))

            async def path(keys: list[str]) -> dict[str, Any]:
                return await call("synapse_inspect", symbols=keys, mode="path")

            async def definition(keys: list[str]) -> dict[str, Any]:
                return await call(
                    "synapse_inspect",
                    symbols=keys[:1],
                    mode="definition",
                    line=2,
                    column=line.index("Price") + 1,
                )

            keys: dict[str, list[str]] = {}
            for m in ("alpha", "beta"):
                page = await call("synapse_orient", terms=["Total", "Price"], path_scope=m)
                fields = page["match_fields"]
                handles = {
                    row[fields.index("n")]: row[fields.index("h")] for row in page["matches"]
                }
                keys[m] = [handles["Total"], handles["Price"]]
                if m not in modules:
                    assert (await path(keys[m]))["status"] == "unavailable"
                    assert "definition_rejected" in await definition(keys[m])
                    continue
                async with asyncio.timeout(30):
                    while True:
                        result = await path(keys[m])
                        if result["status"] == "found":
                            break
                        assert result["coverage"].get("reason") == "pending", result
                        await asyncio.sleep(0.1)
                assert result["coverage"]["provider"] == "go/packages"
                hit = (await definition(keys[m]))["definition"]
                assert hit["h"] == keys[m][1] and hit["file"] == f"{m}/main.go"
            a, b = keys["alpha"], keys["beta"]
            assert (await path([a[0], b[1]]))["status"] == "unavailable"
            if "alpha" in modules:
                before = await path(b)
                source = root / "alpha/main.go"
                source.write_text(source.read_text().replace("func Price", "\nfunc Price"))
                async with asyncio.timeout(30):
                    while True:
                        updated = await definition(a)
                        if "definition" in updated:
                            assert updated["definition"]["line"] == 4, updated
                            break
                        await asyncio.sleep(0.1)
                assert await path(b) == before
                manifest = root / "alpha/go.mod"
                contents = manifest.read_bytes()
                manifest.unlink()
                assert "definition_rejected" in await definition(a)
                assert (await path(a))["status"] == "unavailable"
                assert await path(b) == before
                manifest.write_bytes(contents)

    try:
        asyncio.run(session("alpha", "beta"))
        asyncio.run(session("beta"))
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)
