"""One PHPantom request over explicitly approved PSR-4 sources."""

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from tree_sitter import Parser

from synapse.core.languages import get_installed_language
from synapse.core.semantics.approved import check_approval, directory_fd, read_source
from synapse.core.semantics.evidence import Evidence, Location, Snapshot
from synapse.core.semantics.lsp import call_location, decode_definition, request_definition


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


def _members(root: Path, folder: str, mapping: str) -> tuple[str, ...]:
    folder = folder.removesuffix("/")
    parts = Path(folder).parts
    if (
        not (folder + "/").startswith(mapping)
        or not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", folder)
        or "vendor" in parts
    ):
        raise ValueError
    names: list[str] = []
    with directory_fd(root, parts) as fd, os.scandir(fd) as entries:
        for count, entry in enumerate(entries, 1):
            if count > 256:
                raise ValueError
            if entry.name.endswith(".php"):
                if not entry.is_file(follow_symlinks=False) or len(names) >= 8:
                    raise ValueError
                names.append(f"{folder}/{entry.name}")
    return tuple(sorted(names))


@dataclass(frozen=True, slots=True)
class PhpPackage:
    snapshot: Snapshot
    binary: Path
    sources: tuple[str, ...]
    files: dict[str, bytes]
    source_dir: str | None = None

    @classmethod
    def capture(
        cls,
        root: Path,
        binary: Path,
        sources: tuple[str, ...] = (),
        *,
        source_dir: str | None = None,
    ) -> "PhpPackage":
        check_approval(root, binary)
        manifest = read_source(root, "composer.json", 256 * 1024)
        prefix, directory = _mapping(manifest)
        if source_dir is not None:
            if sources:
                raise ValueError
            sources = _members(root, source_dir, directory)
        if not 1 <= len(sources) <= 8 or len(set(s.lower() for s in sources)) != len(sources):
            raise ValueError
        files: dict[str, bytes] = {}
        parser = Parser(get_installed_language("php"))
        remaining = 4 * 1024 * 1024
        for name in sources:
            relative = name.removeprefix(directory)
            if relative == name or not re.fullmatch(
                r"(?:[A-Za-z_]\w*/)*[A-Za-z_]\w*\.php", relative, re.ASCII
            ):
                raise ValueError
            raw = read_source(root, name, remaining)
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
        return cls(snapshot, binary, sources, files, source_dir)

    def _recapture(self) -> "PhpPackage":
        return self.capture(
            self.snapshot.root,
            self.binary,
            self.sources if self.source_dir is None else (),
            source_dir=self.source_dir,
        )

    def current(self) -> Snapshot | None:
        try:
            return self._recapture().snapshot
        except (ValueError, OSError, RuntimeError, RecursionError):
            return None

    def select(self, file: str, line: int, column: int) -> Location | None:
        if file not in self.sources:
            return None
        return call_location(
            self.files[file],
            file,
            line,
            column,
            language="php",
            identifier="name",
            expression="scoped_call_expression",
            field="name",
        )

    async def definition(self, site: Location) -> Evidence | str:
        try:
            saved = self._recapture()
        except (ValueError, RuntimeError, FileNotFoundError):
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
