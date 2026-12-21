"""Local rust-analyzer probe for one frozen file. No editor or installed client required."""

import asyncio
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from synapse.core.semantics import Location, rust_location

type Row = dict[str, Any]
type Calls = list[tuple[Location, Location | None]]


async def query(
    root: Path,
    binary: Path,
    options: Row,
    sources: Mapping[str, bytes],
    file: str,
    owners: set[int],
    log: Path,
) -> tuple[dict[int, tuple[Location, Calls]], list[Location]]:
    """Owner selectors are one-based declaration name lines in the frozen controls."""
    with log.open("wb") as errors:
        proc = await asyncio.create_subprocess_exec(
            binary,
            cwd=root,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=errors,
        )
    reader, writer = proc.stdout, proc.stdin
    assert reader and writer
    ready = False
    seq = 0

    async def send(**fields: Any) -> None:
        raw = json.dumps(dict(jsonrpc="2.0", **fields)).encode()
        writer.write(f"Content-Length: {len(raw)}\r\n\r\n".encode() + raw)
        await writer.drain()

    async def receive() -> Row:
        nonlocal ready
        header = await reader.readuntil(b"\r\n\r\n")
        (size,) = (
            int(line.split(b":", 1)[1])
            for line in header.splitlines()
            if line.lower().startswith(b"content-length:")
        )
        msg: Row = json.loads(await reader.readexactly(size))
        if msg.get("method") == "experimental/serverStatus":
            ready = msg["params"]["quiescent"] and msg["params"]["health"] != "error"
        if "method" in msg and "id" in msg:
            await send(id=msg["id"], error=dict(code=-32601, message="Unsupported request"))
        return msg

    async def request(method: str, params: Row | None) -> Any:
        nonlocal seq
        seq += 1
        await send(method=method, id=seq, params=params)
        while True:
            msg = await receive()
            if "method" not in msg and msg.get("id") == seq:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg["result"]

    paths = {(root / p).as_uri(): p for p in sources}
    doc = {"uri": (root / file).as_uri()}

    def location(path: str, span: Row) -> Location:
        coords = [span[end][key] for end in ("start", "end") for key in ("line", "character")]
        return rust_location(path, sources[path], coords)

    try:
        async with asyncio.timeout(60):
            result = await request(
                "initialize",
                dict(
                    processId=os.getpid(),
                    rootUri=root.as_uri(),
                    workspaceFolders=[dict(name=root.name, uri=root.as_uri())],
                    capabilities=dict(
                        general=dict(positionEncodings=["utf-8"]),
                        experimental=dict(serverStatusNotification=True),
                        textDocument=dict(
                            publishDiagnostics=dict(tagSupport=dict(valueSet=[1, 2]))
                        ),
                    ),
                    initializationOptions=options,
                ),
            )
            if result["capabilities"].get("positionEncoding") != "utf-8":
                raise ValueError("rust-analyzer must negotiate UTF-8")
            await send(method="initialized", params={})
            await send(
                method="textDocument/didOpen",
                params=dict(
                    textDocument=dict(
                        **doc, languageId="rust", version=1, text=sources[file].decode()
                    )
                ),
            )
            while not ready:
                await receive()
            report = await request(
                "textDocument/diagnostic", dict(textDocument=doc, identifier="rust-analyzer")
            )
            inactive = [
                location(file, item["range"])
                for item in report["items"]
                if item.get("code") == "inactive-code"
            ]
            groups = {}
            lines = sources[file].splitlines()
            for line in sorted(owners):
                col = lines[line - 1].index(b"fn ") + 3
                items = await request(
                    "textDocument/prepareCallHierarchy",
                    dict(textDocument=doc, position=dict(line=line - 1, character=col)),
                )
                if not items or len(items) != 1 or items[0]["uri"] != doc["uri"]:
                    continue
                owner = location(file, items[0]["selectionRange"])
                edges: Calls = []
                for edge in await request("callHierarchy/outgoingCalls", dict(item=items[0])) or []:
                    target = edge["to"]
                    path = paths.get(target["uri"])
                    destination = location(path, target["selectionRange"]) if path else None
                    edges.extend((location(file, span), destination) for span in edge["fromRanges"])
                groups[line] = owner, edges
            if not ready:
                raise RuntimeError("Project changed during hierarchy query")
            await request("shutdown", None)
            await send(method="exit", params=None)
            await proc.wait()
            return groups, inactive
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
