"""LuaLS point lookups in an isolated set of saved Lua files."""

import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from synapse.core.languages import get_installed_language
from synapse.core.semantics.approved import check_approval, read_source
from synapse.core.semantics.evidence import Evidence, Location, Snapshot
from synapse.core.semantics.lsp import call_location, decode_definition, request_definition


@dataclass(frozen=True, slots=True)
class LuaPackage:
    snapshot: Snapshot
    binary: Path
    files: dict[str, bytes]

    @classmethod
    def capture(cls, root: Path, binary: Path, sources: tuple[str, ...]) -> "LuaPackage":
        check_approval(root, binary)
        get_installed_language("lua")
        if not 1 <= len(sources) <= 8 or len({s.lower() for s in sources}) != len(sources):
            raise ValueError
        files: dict[str, bytes] = {}
        remaining = 4 * 1024 * 1024
        for name in sources:
            if not re.fullmatch(r"[A-Za-z0-9_-]+\.lua", name):
                raise ValueError
            raw = read_source(root, name, remaining)
            raw.decode()
            files[name] = raw
            remaining -= len(raw)
        info = binary.stat()
        snapshot = Snapshot.capture(
            root,
            files,
            provider="LuaLS",
            version=repr((info.st_dev, info.st_ino, info.st_ctime_ns)),
            build="lua",
            generation="root-modules-v1",
        )
        return cls(snapshot, binary, files)

    def current(self) -> Snapshot | None:
        try:
            return self.capture(self.snapshot.root, self.binary, tuple(self.files)).snapshot
        except (ValueError, OSError, RuntimeError):
            return None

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

    async def definition(self, site: Location) -> Evidence | str:
        try:
            saved = self.capture(self.snapshot.root, self.binary, tuple(self.files))
        except (ValueError, OSError, RuntimeError):
            return "stale"
        if saved != self or site.file not in saved.files:
            return "stale"
        with TemporaryDirectory() as work:
            root = Path(work).resolve() / "project"
            root.mkdir()
            for name, data in saved.files.items():
                (root / name).write_bytes(data)
            raw = await request_definition(
                root,
                self.binary,
                saved.files,
                site,
                language="lua",
                manifest="",
                args=(f"--logpath={root.parent}", f"--metapath={root.parent / 'meta'}"),
                retries=3,
            )
            if self.current() != self.snapshot:
                return "stale"
            return decode_definition(
                root, self.snapshot, saved.files, site, raw, manifest="", name_range=True
            )
