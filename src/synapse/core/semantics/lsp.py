"""Sequential JSON-RPC requests over one local language server's stdio pipes."""

import asyncio
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tree_sitter import Node, Parser

from synapse.core.languages import get_installed_language
from synapse.core.semantics.evidence import Evidence, Location, Snapshot, utf16_location
from synapse.core.semantics.process import async_process

type Row = dict[str, Any]


class Lsp:
    def __init__(
        self,
        proc: asyncio.subprocess.Process,
        *,
        settings: Row | None = None,
        notify: Callable[[Row], None] | None = None,
    ) -> None:
        if proc.stdout is None or proc.stdin is None:
            raise ValueError("Expected language server stdio pipes")
        self.reader, self.writer = proc.stdout, proc.stdin
        self.settings = settings
        self.notify = notify
        self.seq = 0

    async def send(self, **fields: Any) -> None:
        raw = json.dumps(dict(jsonrpc="2.0", **fields)).encode()
        self.writer.write(f"Content-Length: {len(raw)}\r\n\r\n".encode() + raw)
        await self.writer.drain()

    async def receive(self) -> Row:
        header = await self.reader.readuntil(b"\r\n\r\n")
        (size,) = (
            int(line.split(b":", 1)[1])
            for line in header.splitlines()
            if line.lower().startswith(b"content-length:")
        )
        if not 0 < size <= 16 * 1024 * 1024:
            raise ValueError("Invalid LSP message length")
        msg: Row = json.loads(await self.reader.readexactly(size))
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            raise ValueError("Invalid LSP envelope")
        if "method" in msg and "id" in msg:
            if self.settings is not None and msg["method"] == "workspace/configuration":
                values = [self.settings.get(i.get("section"), {}) for i in msg["params"]["items"]]
                await self.send(id=msg["id"], result=values)
            else:
                await self.send(
                    id=msg["id"], error=dict(code=-32601, message="Unsupported request")
                )
        elif self.notify is not None and "method" in msg:
            self.notify(msg)
        return msg

    async def request(self, method: str, params: Row | None) -> Any:
        self.seq += 1
        await self.send(method=method, id=self.seq, params=params)
        while True:
            msg = await self.receive()
            if "method" not in msg and msg.get("id") == self.seq:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg["result"]


async def request_definition(
    root: Path,
    binary: Path,
    files: dict[str, bytes],
    site: Location,
    *,
    language: str,
    manifest: str,
    args: tuple[str, ...] = (),
    retries: int = 0,
) -> object:
    home = root.parent
    env = dict(HOME=str(home), TMPDIR=str(home), PATH="/usr/bin:/bin")
    async with async_process(root, binary, *args, lsp=True, env=env) as proc:
        client = Lsp(proc, settings={})
        hello = await client.request(
            "initialize",
            dict(
                processId=os.getpid(),
                rootUri=root.as_uri(),
                workspaceFolders=[dict(name=root.name, uri=root.as_uri())],
                capabilities=dict(general=dict(positionEncodings=["utf-16"])),
            ),
        )
        if hello["capabilities"].get("positionEncoding", "utf-16") != "utf-16":
            raise ValueError
        await client.send(method="initialized", params={})
        for name, data in files.items():
            if name != manifest:
                await client.send(
                    method="textDocument/didOpen",
                    params=dict(
                        textDocument=dict(
                            uri=(root / name).as_uri(),
                            languageId=language,
                            version=1,
                            text=data.decode(),
                        )
                    ),
                )
        line, col = site.original
        params = dict(
            textDocument=dict(uri=(root / site.file).as_uri()),
            position=dict(line=line, character=col),
        )
        raw = await client.request("textDocument/definition", params)
        for _ in range(retries):
            if raw not in (None, []):
                break
            await asyncio.sleep(0.25)
            raw = await client.request("textDocument/definition", params)
        await client.request("shutdown", None)
        await client.send(method="exit")
        await proc.wait()
    return raw


def decode_definition(
    root: Path,
    snapshot: Snapshot,
    files: dict[str, bytes],
    site: Location,
    raw: object,
    *,
    manifest: str,
    name_range: bool = False,
) -> Evidence | str:
    if isinstance(raw, list):
        if len(raw) > 1:
            return "ambiguous"
        raw = raw[0] if raw else None
    if raw is None:
        return "unavailable"
    if not isinstance(raw, dict):
        return "invalid-target"
    paths = {(root / k).as_uri(): k for k in files if k != manifest}
    file = paths.get(raw.get("uri", ""))
    span = raw.get("range")
    if not file or not isinstance(span, dict):
        return "invalid-target"
    pos = span.get("start")
    if not isinstance(pos, dict):
        return "invalid-target"
    line, col = pos.get("line"), pos.get("character")
    text = files[file].decode()
    lines = text.split("\n")
    if type(line) is not int or type(col) is not int or not 0 <= line < len(lines) or col < 0:
        return "invalid-target"
    name = files[site.file][site.start : site.end].decode()
    width = len(name.encode("utf-16-le")) // 2
    if name_range:
        end = span.get("end")
        if (
            not isinstance(end, dict)
            or type(end.get("line")) is not int
            or type(end.get("character")) is not int
            or (end["line"], end["character"]) != (line, col + width)
        ):
            return "invalid-target"
        if file == site.file and (line, col) == site.original:
            return "unavailable"
    elif pos != span.get("end"):
        return "invalid-target"
    if col + width > len(lines[line].encode("utf-16-le")) // 2:
        return "invalid-target"
    start = sum(len(s.encode("utf-16-le")) // 2 + 1 for s in lines[:line]) + col
    dest = utf16_location(dict(file=file, start=start, end=start + width), {file: text}, False)
    if files[file][dest.start : dest.end] != name.encode() or (file, dest.start) == (
        site.file,
        site.start,
    ):
        return "invalid-target"
    return Evidence(snapshot, site, "reference", name, (dest,))


def call_location(
    raw: bytes,
    file: str,
    line: int,
    column: int,
    *,
    language: str,
    identifier: str,
    expression: str,
    field: str,
    call_parent: str | None = None,
) -> Location | None:
    """Map the first UTF-8 byte of a saved call name to an LSP position."""
    hit = identifier_at(raw, file, line, column, language, identifier)
    if hit is None:
        return None
    node, location = hit
    if (
        not node.parent
        or node.parent.type != expression
        or node.parent.child_by_field_name(field) != node
    ):
        return None
    if call_parent:
        call = node.parent.parent
        if not call or call.type != call_parent or call.child_by_field_name("name") != node.parent:
            return None
    return location


def identifier_at(
    raw: bytes, file: str, line: int, column: int, language: str, identifier: str
) -> tuple[Node, Location] | None:
    if type(line) is not int or type(column) is not int:
        return None
    lines = raw.split(b"\n")
    if not 1 <= line <= len(lines) or not 1 <= column <= len(lines[line - 1]):
        return None
    start = sum(len(s) + 1 for s in lines[: line - 1]) + column - 1
    tree = Parser(get_installed_language(language)).parse(raw)
    node = tree.root_node.descendant_for_byte_range(start, start + 1)
    if not node or node.start_byte != start or node.type != identifier:
        return None
    units = len(lines[line - 1][: column - 1].decode().encode("utf-16-le")) // 2
    return node, Location(file, start, node.end_byte, (line - 1, units))
