"""Saved direct calls in one translation unit with explicitly approved sibling headers."""

import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from synapse.core.languages import get_installed_language
from synapse.core.semantics.approved import check_approval, read_source
from synapse.core.semantics.evidence import Evidence, Location, Snapshot
from synapse.core.semantics.lsp import call_location, decode_definition, request_definition

_DIRECTIVE = re.compile(
    rb'[ \t]*#[ \t]*(?:include[ \t]*"([\w-]+\.(?:h|hpp))"|pragma[ \t]+once|'
    rb"ifndef[ \t]+\w+|define[ \t]+\w+|endif)[ \t]*"
)


def _check_source(data: bytes, approved: set[bytes]) -> bool:
    data.decode()
    # Restrict preprocessing to literal sibling includes and basic header guards.
    if any(
        token in data
        for token in (b"\x00", b"??", b"%:", b"__has_include", b"__has_embed", b"_Pragma")
    ) or re.search(rb"\\[ \t]*[\r\n]", data):
        raise ValueError
    complete = True
    for line in data.splitlines():
        if b"#" not in line:
            continue
        match = _DIRECTIVE.fullmatch(line)
        if not match:
            raise ValueError
        if match[1] and match[1] not in approved:
            complete = False
    return complete


@dataclass(frozen=True, slots=True)
class ClangPackage:
    snapshot: Snapshot
    binary: Path
    caller: str
    language: str
    files: dict[str, bytes]
    complete: bool

    @classmethod
    def capture(cls, root: Path, binary: Path, sources: tuple[str, ...]) -> "ClangPackage":
        check_approval(root, binary)
        if not 1 <= len(sources) <= 8 or len(set(s.lower() for s in sources)) != len(sources):
            raise ValueError
        (caller,) = (s for s in sources if s.endswith((".c", ".cpp")))
        language = "c" if caller.endswith(".c") else "cpp"
        get_installed_language(language)
        suffix = ".h" if language == "c" else ".hpp"
        files: dict[str, bytes] = {}
        approved = {Path(s).name.encode() for s in sources}
        complete = True
        remaining = 4 * 1024 * 1024
        for name in sources:
            if (
                not re.fullmatch(r"(?:[\w-]+/)*[\w-]+\.\w+", name, re.ASCII)
                or Path(name).parent != Path(caller).parent
                or (name != caller and not name.endswith(suffix))
            ):
                raise ValueError
            raw = read_source(root, name, remaining)
            if not _check_source(raw, approved):
                complete = False
            files[name] = raw
            remaining -= len(raw)
        info = binary.stat()
        snapshot = Snapshot.capture(
            root,
            files,
            provider="clangd",
            version=repr((info.st_dev, info.st_ino, info.st_ctime_ns)),
            build=language,
            generation="sibling-headers-v1",
        )
        return cls(snapshot, binary, caller, language, files, complete)

    def current(self) -> Snapshot | None:
        try:
            return self.capture(self.snapshot.root, self.binary, tuple(self.files)).snapshot
        except (ValueError, OSError, RuntimeError):
            return None

    def select(self, file: str, line: int, column: int) -> Location | None:
        if file != self.caller:
            return None
        return call_location(
            self.files[file],
            file,
            line,
            column,
            language=self.language,
            identifier="identifier",
            expression="call_expression",
            field="function",
        )

    async def definition(self, site: Location) -> Evidence | str:
        try:
            saved = self.capture(self.snapshot.root, self.binary, tuple(self.files))
        except (ValueError, OSError, RuntimeError):
            return "stale"
        if saved != self or site.file != self.caller:
            return "stale"
        if not saved.complete:
            return "unavailable"
        with TemporaryDirectory() as work:
            root = Path(work).resolve() / "project"
            (root / self.caller).parent.mkdir(parents=True)
            for name, data in saved.files.items():
                (root / name).write_bytes(data)
            (root / "compile_flags.txt").write_text("-nostdinc\n-fno-modules\n")
            raw = await request_definition(
                root,
                self.binary,
                saved.files,
                site,
                language=self.language,
                manifest="",
                args=(
                    "--background-index=false",
                    "--enable-config=false",
                    "--clang-tidy=false",
                    f"--compile-commands-dir={root}",
                ),
            )
            if self.current() != self.snapshot:
                return "stale"
            result = decode_definition(
                root, self.snapshot, saved.files, site, raw, manifest="", name_range=True
            )
            if isinstance(result, Evidence) and result.targets[0].file == self.caller:
                return "unavailable"
            return result
