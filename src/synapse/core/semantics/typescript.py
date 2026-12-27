"""Direct calls from a trusted TypeScript compiler on an explicit project snapshot."""

import asyncio
import json
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import ClassVar

from synapse.core.semantics.evidence import Evidence, Location, Snapshot, utf16_location
from synapse.core.semantics.process import async_process, cancellable, run_helper

type Batch = dict[tuple[str, int], tuple[Evidence, ...]]


@dataclass(frozen=True, slots=True)
class TypeScriptCalls:
    VERSION: ClassVar[str] = "6.0.3"
    CONFIGS: ClassVar[tuple[str, ...]] = ("tsconfig.json", "jsconfig.json")
    LANGUAGES: ClassVar[tuple[str, ...]] = ("typescript", "tsx", "javascript")
    SOURCE_SUFFIXES: ClassVar[tuple[str, ...]] = (".ts", ".tsx", ".js")
    node: Path
    helper: Path
    compiler: Path

    @classmethod
    def request(cls, root: Path, texts: Mapping[str, str]) -> bytes:
        return json.dumps(dict(root=root.as_posix(), version=cls.VERSION, sources=texts)).encode()

    def _check_tools(self, root: Path) -> None:
        for tool in (self.node, self.helper, self.compiler):
            if not tool.is_absolute() or not tool.is_file() or tool.resolve().is_relative_to(root):
                raise ValueError("Expected external TypeScript tools")

    def discover(
        self, root: Path, tree: Mapping[str, bool], read: Callable[[str], str], cancel: Event
    ) -> bytes | None:
        """Serve inventoried inputs to the compiler, with one outstanding read at a time."""
        if cancel.is_set():
            return None
        self._check_tools(root)

        async def exchange() -> bytes:
            async with (
                asyncio.timeout(30),
                async_process(
                    self.helper.parent,
                    self.node,
                    str(self.helper),
                    str(self.compiler),
                    "--discover",
                    lsp=True,
                    env=dict(os.environ),
                ) as proc,
            ):
                assert proc.stdin and proc.stdout
                request = dict(root=root.as_posix(), version=self.VERSION, tree=tree)
                proc.stdin.write(json.dumps(request).encode() + b"\n")
                while True:
                    await proc.stdin.drain()
                    line = await proc.stdout.readline()
                    if not line:
                        raise RuntimeError("Discovery stopped early")
                    message = json.loads(line)
                    if not isinstance(message, dict):
                        raise ValueError("Invalid discovery response")
                    if isinstance(name := message.get("read"), str):
                        proc.stdin.write(json.dumps(read(name)).encode() + b"\n")
                        continue
                    size = message.get("size")
                    if type(size) is not int or not 0 < size <= 8 * 1024 * 1024:
                        raise ValueError("Rejected TypeScript project or invalid response")
                    result = await proc.stdout.readexactly(size)
                    if await proc.stdout.read(1):
                        raise ValueError("Trailing discovery response")
                    await proc.wait()
                    return result

        return asyncio.run(cancellable(exchange(), cancel))

    def __call__(self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        return self.export(snapshot, sources, cancel)[0]

    def export(
        self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> tuple[Batch, frozenset[str] | None]:
        if cancel.is_set():
            return {}, None
        self._check_tools(snapshot.root)
        configs = set(self.CONFIGS).intersection(sources)
        if configs != {snapshot.build} or snapshot != Snapshot.capture(
            snapshot.root,
            sources,
            provider="TypeScript",
            version=self.VERSION,
            build=snapshot.build,
            generation=snapshot.generation,
        ):
            raise ValueError("Invalid TypeScript snapshot")
        texts = {name: raw.decode() for name, raw in sources.items()}
        request = self.request(snapshot.root, texts)
        raw = run_helper(
            "TypeScript", [self.node, self.helper], request, cancel, str(self.compiler)
        )
        if raw is None:
            return {}, None
        return self.decode_export(snapshot, sources, texts, raw)

    @staticmethod
    def decode(
        snapshot: Snapshot, sources: Mapping[str, bytes], texts: Mapping[str, str], raw: bytes
    ) -> Batch:
        return TypeScriptCalls.decode_export(snapshot, sources, texts, raw)[0]

    @staticmethod
    def decode_export(
        snapshot: Snapshot, sources: Mapping[str, bytes], texts: Mapping[str, str], raw: bytes
    ) -> tuple[Batch, frozenset[str] | None]:
        result = json.loads(raw)
        if (
            not isinstance(result, dict)
            or result.get("version") != snapshot.version
            or not isinstance(result.get("calls"), list)
        ):
            raise ValueError("Invalid TypeScript response")

        selected: frozenset[str] | None = None
        if "programFiles" in result:
            paths = result["programFiles"]
            if not isinstance(paths, list) or not all(
                isinstance(name, str) and name in sources for name in paths
            ):
                raise ValueError("Invalid TypeScript program files")
            selected = frozenset(paths)

        def span(value: object) -> Location:
            loc = utf16_location(value, texts, True)
            if (
                not isinstance(value, dict)
                or (selected is not None and loc.file not in selected)
                or not loc.file.endswith(TypeScriptCalls.SOURCE_SUFFIXES)
                or loc.file.endswith(".d.ts")
                or "node_modules" in loc.file.split("/")
                or sources[loc.file][loc.start : loc.end].decode() != value.get("text")
            ):
                raise ValueError("Invalid TypeScript name")
            return loc

        batch: Batch = {}
        for row in result["calls"]:
            if not isinstance(row, dict):
                raise ValueError("Invalid TypeScript call")
            site = span(row.get("site"))
            key = site.file, site.start
            if key in batch:
                raise ValueError("Duplicate TypeScript site")
            declaration = "declaration" in row
            if declaration:
                if "owner" in row or "target" in row or not isinstance(row["declaration"], dict):
                    raise ValueError("Invalid TypeScript declaration")
                row = row["declaration"]
            elif "owner" not in row and "target" not in row:
                batch[key] = ()
                continue
            owner, target = span(row.get("owner")), span(row.get("target"))
            if owner.file != site.file or owner.end > site.start:
                raise ValueError("Invalid TypeScript owner")
            batch[key] = (
                Evidence(
                    snapshot,
                    site,
                    "declaration" if declaration else "call",
                    row["target"]["text"],
                    (target,),
                    owner,
                ),
            )
        return batch, selected
