"""Explicit Kotlin caller files and independently reproducible Java classes."""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from zipfile import ZipFile

from synapse.core.semantics.evidence import Evidence, Location, Snapshot, utf16_location
from synapse.core.semantics.process import run_helper
from synapse.core.semantics.roslyn import UnsupportedInputs

type Batch = dict[tuple[str, int], tuple[Evidence, ...]]


def _digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _file(path: Path) -> bytes:
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Expected a canonical regular file")
    return path.read_bytes()


def _decode(
    snap: Snapshot,
    sources: Mapping[str, bytes],
    callers: Mapping[str, str],
    classes: Mapping[str, tuple[list[str], str, str]],
    raw: bytes,
) -> Batch:
    lines = raw.decode().splitlines()
    protocol = "synapse-kotlin/1" if len(callers) == 1 else "synapse-kotlin/2"
    if len(lines) < 3 or lines[0] != protocol or lines[-1] != "done":
        raise UnsupportedInputs("Missing or incomplete Kotlin IR")
    texts = {name: data.decode() for name, data in sources.items()}

    def token(file: str, start: int, name: str) -> Location:
        end = start + len(name.encode("utf-16-le")) // 2
        loc = utf16_location(dict(file=file, start=start, end=end), texts, False)
        if not name or sources[file][loc.start : loc.end] != name.encode():
            raise ValueError("Incorrect compiler position")
        return loc

    targets = {}
    owners: set[str] = set()
    for source, (declarations, entry, binary) in classes.items():
        owner_name = declarations[0]
        if owner_name in owners:
            raise UnsupportedInputs("Duplicate Java class")
        owners.add(owner_name)
        for row in declarations[1:]:
            name, kind, position = row.split("\t")
            key = (f"{owner_name}.{name}", kind)
            if key in targets:
                raise UnsupportedInputs("Ambiguous Java declaration")
            targets[key] = (token(source, int(position), name), entry, binary)

    batch: Batch = {}
    remaining = dict(callers)
    caller = remaining.popitem()[1] if len(remaining) == 1 else None
    for line in lines[1:-1]:
        fields = line.split("\t")
        if len(fields) == 2 and fields[0] == "file":
            caller = remaining.pop(fields[1], None)
            if caller is None:
                raise UnsupportedInputs("Unknown or duplicate IR file")
            continue
        if caller is None:
            raise UnsupportedInputs("Missing Kotlin caller identity")
        name, begin, end, pos, stop, target, param, path, digest = fields
        found = targets.get((target, param))
        if found is None or (path, digest) != found[1:]:
            raise UnsupportedInputs("Unverified JVM origin or signature")
        if not int(begin) < int(pos) < int(stop) <= int(end):
            raise ValueError("Invalid IR span")
        keyword = token(caller, int(begin), "fun")
        data = sources[caller]
        offset = keyword.end
        while offset < len(data) and data[offset] in b" \t":
            offset += 1
        if offset == keyword.end:
            raise UnsupportedInputs("Expected a plain Kotlin function")
        # Only ASCII bytes separate the IR start and the identifier.
        owner = token(caller, int(begin) + offset - keyword.start, name)
        site = token(caller, int(pos), target.rsplit(".", 1)[-1])
        if (caller, site.start) in batch:
            raise ValueError("Duplicate Kotlin site")
        dest = found[0]
        batch[caller, site.start] = (
            Evidence(snap, site, "call", f"{target}({param})", (dest,), owner),
        )
    if remaining or not batch:
        raise UnsupportedInputs("Incomplete Kotlin file set or no IR calls")
    return batch


@dataclass(frozen=True, slots=True)
class KotlinCalls:
    root: Path
    java: Path
    home: Path
    plugin: Path
    plugin_sha256: str
    caller: str
    source: str
    source_sha256: str
    classpath: tuple[Path, ...]
    origin: Path
    archive_sha256: str
    extra_callers: tuple[str, ...] = ()
    extra_sources: tuple[tuple[str, str], ...] = ()

    @property
    def callers(self) -> tuple[str, ...]:
        return (self.caller, *self.extra_callers)

    @property
    def approvals(self) -> tuple[tuple[str, str], ...]:
        return ((self.source, self.source_sha256), *self.extra_sources)

    def _trusted(self) -> None:
        if (
            os.getenv("SYNAPSE_TRUSTED_WORKSPACE") != str(self.root)
            or self.root.resolve(strict=True) != self.root
        ):
            raise ValueError("Expected an exact Kotlin workspace grant")
        if self.root.is_relative_to(self.home):
            raise ValueError("Kotlin distribution overlaps the workspace")
        for path in (self.java, self.home, self.home / "lib", self.home / "build.txt", self.plugin):
            if (
                path.resolve(strict=True) != path
                or path.is_relative_to(self.root)
                or os.pathsep in str(path)
            ):
                raise ValueError("Expected canonical external Kotlin tools")

    def _capture(self, folder: Path | None = None) -> tuple[str, dict[str, bytes], list[Path]]:
        self._trusted()
        if (
            not isinstance(self.classpath, tuple)
            or self.origin not in self.classpath
            or len(set(self.classpath)) != len(self.classpath)
        ):
            raise ValueError("Expected a unique ordered classpath including the origin")
        if (
            not isinstance(self.extra_callers, tuple)
            or not isinstance(self.extra_sources, tuple)
            or len(self.extra_callers) >= 8
            or len(self.extra_sources) >= 8
            or any(not isinstance(item, tuple) or len(item) != 2 for item in self.extra_sources)
        ):
            raise ValueError("Expected up to eight Kotlin files and eight Java approvals")
        sources = {}
        for name, suffix in [
            *((p, ".kt") for p in self.callers),
            *((p, ".java") for p, _ in self.approvals),
        ]:
            path = Path(name)
            if (
                name in sources
                or not name.isprintable()
                or path.is_absolute()
                or path.as_posix() != name
                or ".." in path.parts
                or path.suffix != suffix
            ):
                raise ValueError("Invalid Kotlin build source")
            sources[name] = _file(self.root / path)
        plugin = _file(self.plugin)
        plugin_hash = _digest(plugin)
        if folder is not None:
            if plugin_hash != self.plugin_sha256 or any(
                _digest(sources[name]) != expected for name, expected in self.approvals
            ):
                raise UnsupportedInputs("Unapproved plugin or Java source")
            (folder / "plugin.jar").write_bytes(plugin)
        jars = []
        copies = []
        for i, path in enumerate(self.classpath):
            content = _file(path)
            checksum = _digest(content)
            jars.append((str(path), checksum))
            if folder is None:
                continue
            if path == self.origin and checksum != self.archive_sha256:
                raise UnsupportedInputs("Unapproved Java archive")
            copy = folder / f"{i}.jar"
            copy.write_bytes(content)
            with ZipFile(copy) as archive:
                names = [e.filename for e in archive.infolist() if not e.is_dir()]
                if len(names) != len(set(names)) or any(not n.endswith(".class") for n in names):
                    raise UnsupportedInputs("Expected class-only JARs")
            copies.append(copy)
        build = json.dumps([str(self.java), str(self.home), plugin_hash, str(self.origin), jars])
        return build, sources, copies

    def inputs(self) -> tuple[str, dict[str, bytes]]:
        build, sources, _ = self._capture()
        return build, sources

    def export(self, snap: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        if cancel.is_set():
            return {}
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            build, data, copies = self._capture(folder)
            if data != sources or snap != Snapshot.capture(
                self.root,
                data,
                provider="kotlinc",
                version=snap.version,
                build=build,
                generation=snap.generation,
            ):
                raise ValueError("Kotlin inputs changed before compilation")
            jar = folder / "plugin.jar"

            def stage(name: str) -> Path:
                path = folder / "src" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as file:
                    file.write(data[name])
                return path

            callers = {str(stage(name)): name for name in self.callers}

            def run(*args: str) -> bytes | None:
                self._trusted()
                return run_helper(
                    "kotlinc",
                    [self.java],
                    b"",
                    cancel,
                    *args,
                    env={"HOME": str(folder), "PATH": str(self.java.parent)},
                )

            selected = copies[self.classpath.index(self.origin)]
            classes = {}
            with ZipFile(selected) as archive:
                for i, (source, _) in enumerate(self.approvals):
                    if cancel.is_set():
                        return {}
                    out = folder / f"classes{i}"
                    out.mkdir()
                    decl = run("-cp", str(jar), "KotlinDeclarations", str(stage(source)), str(out))
                    if decl is None:
                        return {}
                    rows = decl.decode().splitlines()
                    member = rows[0].replace(".", "/") + ".class"
                    binary = _file(out / member)
                    if member not in archive.namelist() or archive.read(member) != binary:
                        raise UnsupportedInputs("Java class differs from the controlled build")
                    classes[source] = (rows, f"{selected}!/{member}", _digest(binary))
            lib = self.home / "lib"
            raw = run(
                "-cp",
                str(lib / "*"),
                "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler",
                "-kotlin-home",
                str(self.home),
                "-no-stdlib",
                "-no-reflect",
                "-classpath",
                os.pathsep.join(map(str, (*copies, lib / "kotlin-stdlib.jar"))),
                f"-Xplugin={jar}",
                "-d",
                str(folder / "out"),
                *callers,
            )
            if raw is None:
                return {}
            return _decode(snap, data, callers, classes, raw)
