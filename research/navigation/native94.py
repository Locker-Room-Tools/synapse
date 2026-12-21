"""Replay pinned mixed repositories against the installed Synapse wheel on macOS."""

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tree_sitter import Parser
from tree_sitter_language_pack import cache_dir, downloaded_languages

from synapse.core.config import active_ignore_matcher
from synapse.core.index import SymbolIndex, hash_source
from synapse.core.indexing import iter_source_entries
from synapse.core.languages import detect_language, get_installed_language, to_treesitter_name
from synapse.core.workspace import db_file_path

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).parent))

from research.navigation.native93 import PRIORITY, call, cli, rejected, seed

PINS = {
    "synapse": "a4704a07565d4ef62c4db30736e95ba76b4a4bc6a183a6f867d16280abe8e25a",
    "pflag": "4a1b65f9e69c928d4a5dae8a0c2eb56d0d5b8ee0061847fed969267d22ba7811",
    "serilog": "79ccfa356cf4375fe141de236671be7dcb27ebf4086b04fcc296d57bb66a481e",
}
EXTRA = {"synapse": "javascript", "pflag": "bash", "serilog": "powershell"}
GO = "backends/go/main.go"
PAIRS = {
    "synapse": [
        (GO, "load", 70, "checkInput", "r.checkInput(name, describe)"),
        (
            "src/synapse/core/languages",
            "missing_grammars",
            10,
            "tree_sitter_language_names",
            "tree_sitter_language_names()",
        ),
        ("backends/typescript/calls.cjs", "visit", 135, "direct", "direct(node, name)"),
    ],
    "pflag": [("flag.go", "VisitAll", 304, "sortFlags", "sortFlags(f.formal)")],
    "serilog": [
        (
            "src/Serilog/Parsing/MessageTemplateParser.cs",
            "Parse",
            41,
            "Tokenize",
            "Tokenize(messageTemplate)",
        )
    ],
}


def inventory(root: Path) -> dict[str, str]:
    digest = hashlib.sha256()
    matcher = active_ignore_matcher(root)
    manifests = []
    raw = Counter[str]()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        digest.update(rel.as_posix().encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
        if language := detect_language(path):
            raw[language] += 1
        if (
            path.name in ("go.mod", "Cargo.toml", "pyrightconfig.json", "tsconfig.json")
            or path.suffix == ".csproj"
        ) and not matcher.ignores_relative_path(rel.parts):
            manifests.append(str(rel))
    assert digest.hexdigest() == PINS[root.name], digest.hexdigest()
    files = {rel: lang for _, rel, lang in iter_source_entries(root)}
    print(
        "inventory",
        root.name,
        len(files),
        dict(Counter(files.values())),
        "ignored",
        dict(raw - Counter(files.values())),
        manifests,
    )
    assert {to_treesitter_name(lang) for lang in files.values()} - PRIORITY - {"csharp"} == {
        EXTRA[root.name]
    }
    return files


def audit(root: Path, files: dict[str, str]) -> None:
    index = SymbolIndex(db_file_path(root))
    rows = index.list_indexed_files()
    actual = {f.path: f.language for f in rows}
    assert all(f.content_hash == hash_source((root / f.path).read_bytes()) for f in rows)
    assert actual == files, (set(files) - set(actual), set(actual) - set(files))
    errors = []
    for rel, lang in files.items():
        parser = Parser(get_installed_language(to_treesitter_name(lang)))
        if parser.parse((root / rel).read_bytes()).root_node.has_error:
            errors.append(rel)
    recovered = [rel for rel in errors if index.list_symbols_for_file(rel)]
    print("declarations in error trees", root.name, len(recovered))
    print(
        "indexed",
        root.name,
        len(actual),
        "syntax",
        dict(Counter(files[rel] for rel in errors)),
        errors,
    )


@asynccontextmanager
async def session(root: Path, *, trust: bool = False) -> AsyncIterator[ClientSession]:
    env = dict(os.environ)
    assert "SYNAPSE_TRUSTED_WORKSPACE" not in env and "GOROOT" not in env
    if trust:
        env["SYNAPSE_TRUSTED_WORKSPACE"] = str(root)
    params = StdioServerParameters(
        command="synapse", args=["serve", "--workspace", str(root)], env=env, cwd=root.parent
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        instructions = (await client.initialize()).instructions or ""
        assert ("verified-backend-calls" in instructions) == trust, instructions
        assert {t.name for t in (await client.list_tools()).tools} == {
            "synapse_orient",
            "synapse_inspect",
        }
        yield client


async def matches_in(
    client: ClientSession, root: Path, scope: str, *terms: str
) -> list[tuple[str, int, str]]:
    page = await call(client, root, terms=list(terms), path_scope=scope)
    assert page["coverage"]["scope"] == "ranked-orientation", page
    matches = []
    for row in page["matches"]:
        item = row if isinstance(row, dict) else dict(zip(page["match_fields"], row, strict=False))
        matches.append((item["n"], item["l"], item["h"]))
    return matches


async def handles(
    client: ClientSession, root: Path, scope: str, caller: str, line: int, target: str, needle: str
) -> list[str]:
    matches = await matches_in(client, root, scope, caller, target)
    (start,) = [h for n, at, h in matches if n == caller and at == line]
    (end,) = [h for n, _, h in matches if n == target]
    result = await call(client, root, symbols=[start], focus="source")
    assert needle in result["symbols"][0]["src"]["text"], result
    return [start, end]


async def csharp(client: ClientSession, root: Path) -> None:
    for scope, name, line, text in (
        ("backends/roslyn/PointFact.cs", "Query", 6, "caller.GetRoot()"),
        ("backends/roslyn-project/CallFact.cs", "Query", 9, "document.GetSemanticModelAsync()"),
        (
            "src/Serilog/Capturing/MessageTemplateProcessor.cs",
            "Process",
            32,
            "_propertyBinder.ConstructProperties(",
        ),
    ):
        if (root / scope).is_file():
            rows = await matches_in(client, root, scope, name)
            (key,) = [h for n, at, h in rows if n == name and at == line]
            result = await call(client, root, symbols=[key], focus="source")
            assert text in result["symbols"][0]["src"]["text"], result
            print("source", scope, key, text)


async def structural(
    client: ClientSession, root: Path, keys: list[str], needle: str, site: int | None
) -> None:
    page = await call(client, root, symbols=keys, mode="path", focus="source")
    cov = page["coverage"]
    assert cov["scope"] == "indexed-exact-scoped-calls" and not cov["limits_hit"], page
    assert not cov["exhaustive"] and "generation" not in cov and "provider" not in cov
    if site is None:
        assert page["status"] == "not-found" and not {"src", "nodes", "hops"}.intersection(page), (
            page
        )
    else:
        assert page["status"] == "found" and [n["h"] for n in page["nodes"]] == keys, page
        (hop,) = page["hops"]
        assert (
            hop["line"] == site and hop["res"] == "scoped" and needle in json.dumps(page["src"])
        ), page
    print("structural", root.name, keys, needle, page["status"], site)


async def verified(client: ClientSession, root: Path, keys: list[str], needle: str) -> str:
    async with asyncio.timeout(90):
        while True:
            page = await call(client, root, symbols=keys, mode="path", focus="source")
            cov = page["coverage"]
            assert cov["scope"] == "verified-backend-calls", page
            if page["status"] == "found":
                assert needle in json.dumps(page["src"]), page
                assert [n["h"] for n in page["nodes"]] == keys
                (hop,) = page["hops"]
                assert hop["res"] == "backend" and hop["line"] == 75 and hop["file"] == "main.go"
                assert cov["provider"] == "go/packages" and cov["version"] == "go1.26.2"
                print("verified", cov["generation"], hop, needle)
                return str(cov["generation"])
            assert page["status"] in ("stale", "unavailable") and not {
                "nodes",
                "src",
                "hops",
            }.intersection(page), page
            await asyncio.sleep(0.2)


async def edited(client: ClientSession, root: Path, keys: list[str], needle: str) -> None:
    async with asyncio.timeout(30):
        stale = 0
        while True:
            result = await call(client, root, symbols=keys[:1], focus="source")
            item = result["symbols"][0]
            if needle in item.get("src", {}).get("text", ""):
                print("visible", root.name, needle, "stale samples", stale)
                return
            assert item.get("src_stale") and "src" not in item, result
            stale += 1
            await asyncio.sleep(0.3)


def compile_go(module: Path, *, invalid: bool = False) -> None:
    build = subprocess.run(
        ["go", "build", "-mod=readonly", "-o", os.devnull, "."],
        cwd=module,
        capture_output=True,
        timeout=90,
    )
    if invalid:
        assert build.returncode != 0 and b"undefined: missingFlag" in build.stderr, build
    else:
        build.check_returncode()


async def nested(root: Path, parent: ClientSession, outer: list[str]) -> None:
    module = root / "backends/go"
    source = module / "main.go"
    original = source.read_text()
    before = "r.checkInput(name, describe)"
    compile_go(module)
    try:
        async with session(module, trust=True) as child:
            inner = await handles(child, module, "main.go", "load", 70, "checkInput", before)
            assert set(inner).isdisjoint(outer)
            await structural(child, root, outer, before, 75)
            first = await verified(child, module, inner, before)
            for arg in ("missingFlag", "(describe)"):
                needle = f"r.checkInput(name, {arg})"
                temp = source.with_suffix(".tmp")
                temp.write_text(original.replace(before, needle, 1))
                temp.replace(source)
                await asyncio.gather(
                    edited(parent, root, outer, needle), edited(child, module, inner, needle)
                )
                compile_go(module, invalid=arg == "missingFlag")
                await structural(parent, root, outer, needle, 75)
                if arg == "missingFlag":
                    states = []
                    for _ in range(6):
                        page = await call(child, module, symbols=inner, mode="path", focus="source")
                        assert page["coverage"]["scope"] == "verified-backend-calls"
                        assert (
                            page["status"] in ("stale", "unavailable")
                            and "generation" not in page["coverage"]
                        ), page
                        assert not {"src", "nodes", "hops"}.intersection(page)
                        states.append(page["status"])
                        await asyncio.sleep(0.2)
                    print("withheld", states)
                else:
                    assert await verified(child, module, inner, needle) != first
    finally:
        cli("watch", "stop", "--workspace", module).check_returncode()


async def run(inputs: Path, full: bool) -> None:
    cache = Path(cache_dir()).resolve()
    assert cache.is_relative_to(Path.cwd() / "home") and not downloaded_languages()
    if full:
        shutil.copytree(inputs / "grammars", cache, dirs_exist_ok=True)
    else:
        seed(inputs, cache, PRIORITY)
    store = Path(os.environ["SYNAPSE_DATA_DIR"]) / "managed/go"
    shutil.copytree(inputs / "go", store / "v1")
    (store / "active").write_bytes(b"v1")
    shutil.copytree(inputs / "modules", Path.home() / "go/pkg/mod", dirs_exist_ok=True)
    roots = [Path.cwd() / name for name in PINS]
    for root in roots:
        shutil.copytree(inputs / "roots" / root.name, root)
    sources = {root: inventory(root) for root in roots}
    try:
        async with session(roots[0]) as client:
            if not full:
                for root in roots:
                    assert set(downloaded_languages()) == PRIORITY
                    rejected(
                        await call(client, root, terms=[PAIRS[root.name][0][1]]), {EXTRA[root.name]}
                    )
                    print("missing", root.name, EXTRA[root.name])
                seed(inputs, cache, set(EXTRA.values()))
            print(
                "cache",
                len(list(cache.glob("*.dylib"))),
                sum(p.stat().st_size for p in cache.glob("*.dylib")),
            )
            for root in roots:
                for args in PAIRS[root.name]:
                    keys = await handles(client, root, *args)
                    site = {"load": 75, "VisitAll": 312, "Parse": 45}.get(args[1])
                    await structural(client, root, keys, args[-1], site)
                    if args[0] == GO:
                        outer = keys
                await csharp(client, root)
                audit(root, sources[root])
            await nested(roots[0], client, outer)
    finally:
        for root in roots:
            cli("watch", "stop", "--workspace", root).check_returncode()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    if sys.argv[2] not in ("priority", "full"):
        raise SystemExit("Expected priority or full")
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2] == "full"))
