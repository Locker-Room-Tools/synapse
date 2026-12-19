"""Exercise caller-owned Rust and Go paths over an in-memory MCP connection."""

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from unittest.mock import patch

import anyio
from mcp import ClientSession
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import TextContent

from research.navigation import native19, native23
from research.navigation.native10 import inputs as rust_inputs
from synapse.core.indexing import index_workspace
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET, ORIENT_DEFAULT_TOKEN_BUDGET
from synapse.core.semantics import Evidence, GoProducer, RustProducer, Snapshot
from synapse.core.watch import (
    SemanticWorkspace,
    ensure_watch_daemon,
    read_watch_status,
    wait_for_watch_to_stop,
)
from synapse.core.watch.supervisor import request_watch_stop
from synapse.mcp.instructions import SERVER_INSTRUCTIONS
from synapse.mcp.profiles import ToolProfile
from synapse.mcp.server import register_tools


async def call(client: ClientSession, root: Path | None, **args: object) -> str:
    orient = "terms" in args
    name = "synapse_orient" if orient else "synapse_inspect"
    if root is not None:
        args["workspace_path"] = str(root)
    reply = await client.call_tool(name, args)
    assert not reply.isError and reply.structuredContent is None, reply
    (content,) = reply.content
    assert isinstance(content, TextContent)
    limit = ORIENT_DEFAULT_TOKEN_BUDGET if orient else INSPECT_DEFAULT_TOKEN_BUDGET
    assert len(content.text) <= 4 * limit
    return content.text


@dataclass(frozen=True, slots=True)
class Case:
    language: str
    provider: str
    version: str
    build: str
    data: dict[str, bytes]
    nodes: list[tuple[str, str, int]]
    sites: list[tuple[str, int, int]]


def describe(root: Path, producer: RustProducer | GoProducer) -> Case:
    if isinstance(producer, RustProducer):
        language, provider = "rust", "rust-analyzer"
        version = (
            subprocess.check_output([producer.analyzer, "--version"], text=True)
            .strip()
            .removeprefix("rust-analyzer ")
        )
        build = native23.configuration(True)
        data = rust_inputs(root)
        nodes = [
            ("run", native23.CLIENT, 1),
            ("choose", native23.ENGINE, 5),
            ("value", "engine/src/fast.rs", 1),
        ]
        sites = [(native23.CLIENT, 1, 31), (native23.ENGINE, 7, 13)]
    else:
        language, provider = "go", "go/packages"
        os_name, arch, version = subprocess.check_output(
            ["go", "env", "GOOS", "GOARCH", "GOVERSION"], text=True
        ).splitlines()
        query = dict(Root=str(root), Build=dict(GOOS=os_name, GOARCH=arch, Tags=[]))
        build = subprocess.check_output(
            [producer.helper, "--describe"], input=json.dumps(query), text=True
        )
        data = {f: (root / f).read_bytes() for f in native19.FILES}
        nodes = [
            ("main", native19.CALLER, 8),
            ("direct", native19.CALLER, 5),
            ("Run", native19.METHODS, 7),
        ]
        lines = data[native19.CALLER].splitlines()
        sites = [
            (native19.CALLER, 8, lines[7].index(b"direct") + 1),
            (native19.CALLER, 5, lines[4].index(b"Run") + 1),
        ]

    return Case(language, provider, version, build, data, nodes, sites)


def orient_handles(page: str) -> dict[tuple[str, str, int], str]:
    result = json.loads(page)
    handles = {}
    for row in result["matches"]:
        item = (
            row if isinstance(row, dict) else dict(zip(result["match_fields"], row, strict=False))
        )
        handles[item["n"], result["files"][item["f"]], item["l"]] = item["h"]
    return handles


def check_path(wire: str, case: Case, expected: list[str], generation: str) -> None:
    path = json.loads(wire)
    assert path["status"] == "found" and path["src"], path
    assert [n["h"] for n in path["nodes"]] == expected
    coverage = path["coverage"]
    assert not coverage["exhaustive"] and not coverage["limits_hit"]
    assert (
        coverage["provider"],
        coverage["version"],
        coverage["generation"],
    ) == (case.provider, case.version, generation)
    assert all(h["res"] == "backend" and h["use"] == "invocation" for h in path["hops"])
    assert [(h["file"], h["line"], h["column"]) for h in path["hops"]] == case.sites


async def exercise(root: Path, producer: RustProducer | GoProducer) -> None:
    if isinstance(producer, RustProducer):
        native23.setup(root)
    else:
        native19.fixture(root)
    case = describe(root, producer)
    assert not index_workspace(root).failed_files
    release = Event()
    jobs: list[Snapshot] = []

    def produce(
        snap: Snapshot, raw: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        jobs.append(snap)
        while not release.wait(0.05):
            if cancel.is_set():
                return {}
        return producer(snap, raw, cancel)

    host = SemanticWorkspace(
        root,
        provider=case.provider,
        version=case.version,
        path_languages=(case.language,),
        inputs=lambda: (case.build, {f: (root / f).read_bytes() for f in case.data}),
        produce=produce,
    )
    plain = FastMCP("synapse", instructions=SERVER_INSTRUCTIONS)
    register_tools(plain, ToolProfile.DEFAULT)
    server = FastMCP("synapse", instructions=SERVER_INSTRUCTIONS)
    register_tools(server, ToolProfile.DEFAULT, workspace=host)
    assert not jobs
    try:
        watcher = ensure_watch_daemon(root)
        assert watcher.backend == "shared-events"
        with host.watch():
            async with create_connected_server_and_client_session(plain) as other:
                async with create_connected_server_and_client_session(server) as client:
                    tools = (await client.list_tools()).tools
                    assert tools == (await other.list_tools()).tools
                    assert {t.name for t in tools} == {"synapse_orient", "synapse_inspect"}
                    terms = [n for n, _, _ in case.nodes]
                    page = await call(client, root, terms=terms)
                    assert page == await call(other, root, terms=terms)
                    handles = orient_handles(page)
                    expected = [handles[n] for n in case.nodes]
                    endpoints = [expected[0], expected[-1]]
                    source = await call(client, root, symbols=[expected[0]], focus="source")
                    assert json.loads(source)["symbols"][0]["src"]["text"]
                    pending = json.loads(await call(client, root, symbols=endpoints, mode="path"))
                    assert pending["status"] == "unavailable" and "hops" not in pending
                    structural = await call(other, root, symbols=endpoints, mode="path")
                    assert (
                        json.loads(structural)["coverage"]["scope"] == "indexed-exact-scoped-calls"
                    )
                    release.set()
                    start = monotonic()
                    while (snap := host.current()) is None:
                        assert not host.error and monotonic() - start < 180, host.error
                        await anyio.sleep(0.05)
                    for keys in (endpoints, expected):
                        wire = await call(client, root, symbols=keys, mode="path", focus="source")
                        check_path(wire, case, expected, snap.generation)
                        print(case.language, len(keys), len(wire), case.sites, flush=True)
                assert host.current() == snap and jobs == [snap]
                assert await call(other, root, symbols=endpoints, mode="path") == structural
                assert await call(other, root, symbols=[expected[0]], focus="source") == source
                assert read_watch_status(root).pid == watcher.pid
        assert host.current() is None and read_watch_status(root).running
    finally:
        request_watch_stop(root)
        assert wait_for_watch_to_stop(root)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        with patch.dict(
            os.environ,
            SYNAPSE_DATA_DIR=str(base / "data"),
            SYNAPSE_SHARED_WATCH="1",
            SYNAPSE_NO_IGNORE_BOOTSTRAP="1",
            SYNAPSE_WATCH_EVENTS="1",
        ):
            anyio.run(exercise, base / "go", GoProducer(Path(sys.argv[1]).resolve()))
            anyio.run(
                exercise, base / "rust", RustProducer(*(Path(s).resolve() for s in sys.argv[2:5]))
            )
