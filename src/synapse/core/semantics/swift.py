"""One SourceKit-LSP request against a private copy of a saved SwiftPM target."""

import asyncio
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from tree_sitter import Parser

from synapse.core.languages import get_installed_language
from synapse.core.semantics.evidence import Evidence, Location, Snapshot, utf16_location
from synapse.core.semantics.lsp import Lsp
from synapse.core.semantics.process import async_process

_MANIFEST = re.compile(
    rb"// swift-tools-version: 6\.0\nimport PackageDescription\n"
    rb'let package = Package\(name: "([A-Za-z][A-Za-z0-9_]*)", '
    rb'targets: \[\.target\(name: "\1", path: "\."\)\]\)\n?'
)


def _identity(path: Path) -> tuple[int, int, int]:
    info = path.lstat()
    return info.st_dev, info.st_ino, info.st_ctime_ns


@dataclass(frozen=True, slots=True)
class SwiftPackage:
    snapshot: Snapshot
    binary: Path
    files: dict[str, bytes]

    @classmethod
    def capture(cls, root: Path, binary: Path) -> "SwiftPackage":
        if (
            os.name != "posix"
            or not root.is_absolute()
            or os.getenv("SYNAPSE_TRUSTED_WORKSPACE") != str(root)
        ):
            raise PermissionError
        if root.resolve(strict=True) != root:
            raise PermissionError
        if (
            not binary.is_absolute()
            or binary.is_relative_to(root)
            or binary.resolve(strict=True) != binary
            or not binary.is_file()
            or not os.access(binary, os.X_OK)
        ):
            raise PermissionError
        version = repr(_identity(binary))
        stamps = [_identity(root)]
        files: dict[str, bytes] = {}
        remaining = 4 * 1024 * 1024
        for path in root.iterdir():
            info = path.lstat()
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or not re.fullmatch(r"[A-Za-z0-9_-]+\.swift", path.name)
                or len(files) >= 64
                or info.st_size > remaining
            ):
                raise ValueError
            stamps.append((info.st_dev, info.st_ino, info.st_ctime_ns))
            with os.fdopen(
                os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
            ) as stream:
                if not os.path.samestat(info, os.fstat(stream.fileno())):
                    raise ValueError
                data = stream.read(remaining + 1)
            if len(data) != info.st_size:
                raise ValueError
            data.decode()
            remaining -= len(data)
            files[path.name] = data
        if not _MANIFEST.fullmatch(files.get("Package.swift", b"")):
            raise ValueError
        snapshot = Snapshot.capture(
            root,
            files,
            provider="sourcekit-lsp",
            version=version,
            build="swiftpm",
            generation=repr(sorted(stamps)),
        )
        return cls(snapshot, binary, files)

    def current(self) -> Snapshot | None:
        try:
            return self.capture(self.snapshot.root, self.binary).snapshot
        except (OSError, ValueError, RuntimeError):
            return None

    def select(self, file: str, line: int, column: int) -> Location | None:
        if (
            file == "Package.swift"
            or file not in self.files
            or type(line) is not int
            or type(column) is not int
            or line < 1
            or column < 1
        ):
            return None
        raw = self.files[file]
        lines = raw.split(b"\n")
        if line > len(lines) or column > len(lines[line - 1]):
            return None
        start = sum(len(s) + 1 for s in lines[: line - 1]) + column - 1
        tree = Parser(get_installed_language("swift")).parse(raw)
        node = tree.root_node.descendant_for_byte_range(start, start + 1)
        if not node or node.start_byte != start or node.type != "simple_identifier":
            return None
        units = len(lines[line - 1][: column - 1].decode().encode("utf-16-le")) // 2
        return Location(file, start, node.end_byte, (line - 1, units))

    async def definition(self, site: Location) -> Evidence | str:
        saved = self.capture(self.snapshot.root, self.binary)
        if saved != self:
            return "stale"
        with TemporaryDirectory() as work:
            home = Path(work).resolve()
            root = home / "package"
            root.mkdir()
            for name, data in saved.files.items():
                (root / name).write_bytes(data)
            env = dict(HOME=str(home), TMPDIR=str(home), PATH="/usr/bin:/bin")
            async with async_process(
                root, self.binary, "--scratch-path", str(home / "build"), lsp=True, env=env
            ) as proc:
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
                for name, data in saved.files.items():
                    if name != "Package.swift":
                        await client.send(
                            method="textDocument/didOpen",
                            params=dict(
                                textDocument=dict(
                                    uri=(root / name).as_uri(),
                                    languageId="swift",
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
                for _ in range(9):
                    if raw not in (None, []):
                        break
                    await asyncio.sleep(0.25)
                    raw = await client.request("textDocument/definition", params)
                await client.request("shutdown", None)
                await client.send(method="exit")
                await proc.wait()
            if self.current() != self.snapshot:
                return "stale"
            return saved._decode(root, site, raw)

    def _decode(self, root: Path, site: Location, raw: object) -> Evidence | str:
        if isinstance(raw, list):
            if len(raw) > 1:
                return "ambiguous"
            raw = raw[0] if raw else None
        if raw is None:
            return "unavailable"
        if not isinstance(raw, dict):
            return "invalid-target"
        paths = {(root / k).as_uri(): k for k in self.files if k != "Package.swift"}
        file = paths.get(raw.get("uri", ""))
        span = raw.get("range")
        if not file or not isinstance(span, dict) or span.get("start") != span.get("end"):
            return "invalid-target"
        pos = span.get("start")
        if not isinstance(pos, dict):
            return "invalid-target"
        line, col = pos.get("line"), pos.get("character")
        text = self.files[file].decode()
        lines = text.split("\n")
        if type(line) is not int or type(col) is not int or not 0 <= line < len(lines) or col < 0:
            return "invalid-target"
        name = self.files[site.file][site.start : site.end].decode()
        width = len(name.encode("utf-16-le")) // 2
        if col + width > len(lines[line].encode("utf-16-le")) // 2:
            return "invalid-target"
        start = sum(len(s.encode("utf-16-le")) // 2 + 1 for s in lines[:line]) + col
        dest = utf16_location(dict(file=file, start=start, end=start + width), {file: text}, False)
        if self.files[file][dest.start : dest.end] != name.encode() or (file, dest.start) == (
            site.file,
            site.start,
        ):
            return "invalid-target"
        return Evidence(self.snapshot, site, "reference", name, (dest,))
