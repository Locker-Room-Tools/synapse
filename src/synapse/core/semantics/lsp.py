"""Sequential JSON-RPC requests over one local language server's stdio pipes."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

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
