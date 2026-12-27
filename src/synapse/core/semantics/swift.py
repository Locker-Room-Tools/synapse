"""One SourceKit-LSP request against a private copy of a saved SwiftPM target."""

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from tree_sitter import Parser

from synapse.core.languages import get_installed_language
from synapse.core.semantics.evidence import Evidence, Location, Snapshot
from synapse.core.semantics.lsp import decode_definition, request_definition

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
            raw = await request_definition(
                root,
                self.binary,
                saved.files,
                site,
                language="swift",
                manifest="Package.swift",
                args=("--scratch-path", str(home / "build")),
                retries=9,
            )
            if self.current() != self.snapshot:
                return "stale"
            return saved._decode(root, site, raw)

    def _decode(self, root: Path, site: Location, raw: object) -> Evidence | str:
        return decode_definition(
            root, self.snapshot, self.files, site, raw, manifest="Package.swift"
        )
