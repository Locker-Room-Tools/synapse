"""One rust-analyzer LSP session for an explicit source generation."""

import asyncio
import os
from collections.abc import Mapping
from pathlib import Path

from synapse.core.semantics.evidence import Location
from synapse.core.semantics.lsp import Lsp, Row
from synapse.core.semantics.rust_scip import rust_location

type Calls = list[tuple[Location, Location | None]]
type Point = tuple[int, int]
type Report = tuple[dict[Point, tuple[Location, Calls]], list[Location]]


async def hierarchy(
    proc: asyncio.subprocess.Process,
    root: Path,
    options: Row,
    sources: Mapping[str, bytes],
    owners: dict[str, set[Point]],
) -> dict[str, Report]:
    """Collect diagnostics and outgoing calls at zero-based UTF-8 declaration positions."""
    ready = False

    def status(msg: Row) -> None:
        nonlocal ready
        if msg.get("method") == "experimental/serverStatus":
            if msg["params"]["health"] == "error":
                raise RuntimeError("rust-analyzer reported a project error")
            ready = msg["params"]["quiescent"] is True

    client = Lsp(proc, notify=status)
    paths = {(root / p).as_uri(): p for p in sources}

    def location(path: str, span: Row) -> Location:
        coords = [span[end][key] for end in ("start", "end") for key in ("line", "character")]
        return rust_location(path, sources[path], coords)

    result = await client.request(
        "initialize",
        dict(
            processId=os.getpid(),
            rootUri=root.as_uri(),
            workspaceFolders=[dict(name=root.name, uri=root.as_uri())],
            capabilities=dict(
                general=dict(positionEncodings=["utf-8"]),
                experimental=dict(serverStatusNotification=True),
                textDocument=dict(publishDiagnostics=dict(tagSupport=dict(valueSet=[1, 2]))),
            ),
            initializationOptions=options,
        ),
    )
    if result["capabilities"].get("positionEncoding") != "utf-8":
        raise ValueError("rust-analyzer must negotiate UTF-8")
    await client.send(method="initialized", params={})
    docs = {file: {"uri": (root / file).as_uri()} for file in owners}
    for file, doc in docs.items():
        await client.send(
            method="textDocument/didOpen",
            params=dict(
                textDocument=dict(**doc, languageId="rust", version=1, text=sources[file].decode())
            ),
        )
    while not ready:
        await client.receive()
    reports = {}
    for file, doc in docs.items():
        report = await client.request(
            "textDocument/diagnostic", dict(textDocument=doc, identifier="rust-analyzer")
        )
        inactive = [
            location(file, item["range"])
            for item in report["items"]
            if item.get("code") == "inactive-code"
        ]
        groups = {}
        for line, col in sorted(owners[file]):
            items = await client.request(
                "textDocument/prepareCallHierarchy",
                dict(textDocument=doc, position=dict(line=line, character=col)),
            )
            if not items or len(items) != 1 or items[0]["uri"] != doc["uri"]:
                continue
            owner = location(file, items[0]["selectionRange"])
            edges: Calls = []
            for edge in (
                await client.request("callHierarchy/outgoingCalls", dict(item=items[0])) or []
            ):
                target = edge["to"]
                path = paths.get(target["uri"])
                destination = location(path, target["selectionRange"]) if path else None
                edges.extend((location(file, span), destination) for span in edge["fromRanges"])
            groups[line, col] = owner, edges
        reports[file] = groups, inactive
    if not ready:
        raise RuntimeError("Project changed during hierarchy query")
    await client.request("shutdown", None)
    await client.send(method="exit", params=None)
    await proc.wait()
    return reports
