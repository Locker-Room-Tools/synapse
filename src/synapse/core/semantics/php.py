"""One PHPantom request over explicitly approved PSR-4 sources."""

import hashlib
import json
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


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _mapping(raw: bytes) -> tuple[str, str]:
    data = json.loads(raw.decode(), object_pairs_hook=_unique)
    autoload = data.get("autoload") if isinstance(data, dict) else None
    if not isinstance(autoload, dict) or set(autoload) != {"psr-4"}:
        raise ValueError
    mapping = autoload["psr-4"]
    if not isinstance(mapping, dict) or len(mapping) != 1:
        raise ValueError
    prefix, directory = next(iter(mapping.items()))
    if (
        not re.fullmatch(r"(?:[A-Za-z_]\w*\\)+", prefix, re.ASCII)
        or not isinstance(directory, str)
        or not re.fullmatch(r"(?:[A-Za-z0-9_-]+/)+", directory)
    ):
        raise ValueError
    return prefix, directory


def _read(root: Path, name: str, limit: int) -> bytes:
    # Open each component relative to its parent so a symlink swap cannot redirect a read.
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for directory in name.split("/")[:-1]:
            child = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        with os.fdopen(
            os.open(Path(name).name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb"
        ) as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
                raise ValueError
            raw = stream.read(limit + 1)
            if len(raw) != info.st_size:
                raise ValueError
            return raw
    finally:
        os.close(fd)


@dataclass(frozen=True, slots=True)
class PhpPackage:
    snapshot: Snapshot
    binary: Path
    sources: tuple[str, ...]
    files: dict[str, bytes]

    @classmethod
    def capture(cls, root: Path, binary: Path, sources: tuple[str, ...]) -> "PhpPackage":
        if (
            os.name != "posix"
            or not root.is_absolute()
            or os.getenv("SYNAPSE_TRUSTED_WORKSPACE") != str(root)
            or root.resolve(strict=True) != root
            or not binary.is_absolute()
            or binary.is_relative_to(root)
            or binary.resolve(strict=True) != binary
            or not binary.is_file()
            or not os.access(binary, os.X_OK)
        ):
            raise PermissionError
        if not 1 <= len(sources) <= 8 or len(set(s.lower() for s in sources)) != len(sources):
            raise ValueError
        manifest = _read(root, "composer.json", 256 * 1024)
        prefix, directory = _mapping(manifest)
        files: dict[str, bytes] = {}
        parser = Parser(get_installed_language("php"))
        remaining = 4 * 1024 * 1024
        for name in sources:
            relative = name.removeprefix(directory)
            if relative == name or not re.fullmatch(
                r"(?:[A-Za-z_]\w*/)*[A-Za-z_]\w*\.php", relative, re.ASCII
            ):
                raise ValueError
            raw = _read(root, name, remaining)
            raw.decode()
            tree = parser.parse(raw).root_node
            namespaces = [n for n in tree.named_children if n.type == "namespace_definition"]
            classes = [n for n in tree.named_children if n.type == "class_declaration"]
            if (
                tree.has_error
                or len(namespaces) != 1
                or len(classes) != 1
                or namespaces[0].end_byte > classes[0].start_byte
            ):
                raise ValueError
            ns = namespaces[0].child_by_field_name("name")
            symbol = classes[0].child_by_field_name("name")
            expected = prefix + relative[:-4].replace("/", "\\")
            if (
                not ns
                or not symbol
                or not ns.text
                or not symbol.text
                or ns.text + b"\\" + symbol.text != expected.encode()
            ):
                raise ValueError
            files[name] = raw
            remaining -= len(raw)
        info = binary.stat()
        snapshot = Snapshot.capture(
            root,
            files,
            provider="phpantom",
            version=repr((info.st_dev, info.st_ino, info.st_ctime_ns)),
            build="psr-4",
            generation=hashlib.sha256(manifest).hexdigest(),
        )
        files["composer.json"] = json.dumps({"autoload": {"psr-4": {prefix: directory}}}).encode()
        return cls(snapshot, binary, sources, files)

    def current(self) -> Snapshot | None:
        try:
            return self.capture(self.snapshot.root, self.binary, self.sources).snapshot
        except (ValueError, OSError, RuntimeError, RecursionError):
            return None

    def select(self, file: str, line: int, column: int) -> Location | None:
        if file not in self.sources or type(line) is not int or type(column) is not int:
            return None
        raw = self.files[file]
        lines = raw.split(b"\n")
        if not 1 <= line <= len(lines) or not 1 <= column <= len(lines[line - 1]):
            return None
        start = sum(len(s) + 1 for s in lines[: line - 1]) + column - 1
        tree = Parser(get_installed_language("php")).parse(raw)
        node = tree.root_node.descendant_for_byte_range(start, start + 1)
        if (
            not node
            or node.start_byte != start
            or node.type != "name"
            or not node.parent
            or node.parent.type != "scoped_call_expression"
            or node.parent.child_by_field_name("name") != node
        ):
            return None
        units = len(lines[line - 1][: column - 1].decode().encode("utf-16-le")) // 2
        return Location(file, start, node.end_byte, (line - 1, units))

    async def definition(self, site: Location) -> Evidence | str:
        try:
            saved = self.capture(self.snapshot.root, self.binary, self.sources)
        except (ValueError, RuntimeError):
            return "stale"
        if saved != self or site.file not in saved.sources:
            return "stale"
        with TemporaryDirectory() as work:
            root = Path(work).resolve() / "package"
            for name, data in saved.files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            raw = await request_definition(
                root, self.binary, saved.files, site, language="php", manifest="composer.json"
            )
            if self.current() != self.snapshot:
                return "stale"
            return decode_definition(
                root, self.snapshot, saved.files, site, raw, manifest="composer.json"
            )
