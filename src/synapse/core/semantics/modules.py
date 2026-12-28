"""Point lookups in isolated sets of approved modules."""

import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import ClassVar, Self

from synapse.core.languages import get_installed_language
from synapse.core.semantics.approved import check_approval, read_source
from synapse.core.semantics.evidence import Evidence, Location, Snapshot
from synapse.core.semantics.lsp import call_location, decode_definition, request_definition


@dataclass(frozen=True, slots=True)
class RootModules:
    language: ClassVar[str]
    provider: ClassVar[str]
    source_pattern: ClassVar[str]
    snapshot: Snapshot
    binary: Path
    files: dict[str, bytes]

    @classmethod
    def capture(cls, root: Path, binary: Path, sources: tuple[str, ...]) -> Self:
        return cls._read(root, binary, sources)

    @classmethod
    def _read(cls, root: Path, binary: Path, sources: tuple[str, ...]) -> Self:
        check_approval(root, binary)
        get_installed_language(cls.language)
        if not 1 <= len(sources) <= 8 or len({s.lower() for s in sources}) != len(sources):
            raise ValueError
        files: dict[str, bytes] = {}
        remaining = 4 * 1024 * 1024
        for name in sources:
            if not re.fullmatch(cls.source_pattern, name):
                raise ValueError
            raw = read_source(root, name, remaining)
            raw.decode()
            files[name] = raw
            remaining -= len(raw)
        info = binary.stat()
        snapshot = Snapshot.capture(
            root,
            files,
            provider=cls.provider,
            version=repr((info.st_dev, info.st_ino, info.st_ctime_ns)),
            build=cls.language,
            generation="root-modules-v1",
        )
        return cls(snapshot, binary, files)

    def current(self) -> Snapshot | None:
        try:
            return self._read(self.snapshot.root, self.binary, tuple(self.files)).snapshot
        except (ValueError, OSError, RuntimeError):
            return None

    def arguments(self, home: Path) -> tuple[str, ...]:
        raise NotImplementedError

    async def definition(self, site: Location) -> Evidence | str:
        try:
            saved = self._read(self.snapshot.root, self.binary, tuple(self.files))
        except (ValueError, OSError, RuntimeError):
            return "stale"
        if saved != self or site.file not in saved.files:
            return "stale"
        with TemporaryDirectory() as work:
            root = Path(work).resolve() / "project"
            root.mkdir()
            for name, data in saved.files.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            raw = await request_definition(
                root,
                self.binary,
                saved.files,
                site,
                language=self.language,
                manifest="",
                args=self.arguments(root.parent),
                retries=3,
            )
            if self.current() != self.snapshot:
                return "stale"
            return decode_definition(
                root, self.snapshot, saved.files, site, raw, manifest="", name_range=True
            )


class LuaPackage(RootModules):
    language = "lua"
    provider = "LuaLS"
    source_pattern = r"(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.lua"

    def arguments(self, home: Path) -> tuple[str, ...]:
        return (f"--logpath={home}", f"--metapath={home / 'meta'}")

    def select(self, file: str, line: int, column: int) -> Location | None:
        if file not in self.files:
            return None
        return call_location(
            self.files[file],
            file,
            line,
            column,
            language="lua",
            identifier="identifier",
            expression="dot_index_expression",
            field="field",
            call_parent="function_call",
        )
