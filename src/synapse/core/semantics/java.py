"""Fixed dispatch and declaration evidence from one explicitly supplied javac build."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import cast

from synapse.core.semantics.evidence import Evidence, Location, Role, Snapshot, utf16_location
from synapse.core.semantics.gradle import GradleExport
from synapse.core.semantics.java_build import JavaBuild
from synapse.core.semantics.process import run_helper
from synapse.core.trust import is_trusted

type Batch = dict[tuple[str, int], tuple[Evidence, ...]]
_PROTOCOL = "synapse-javac/1"


def _file(path: Path) -> bytes:
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Expected a canonical regular file")
    return path.read_bytes()


def javac_version(raw: bytes, expected: str = _PROTOCOL) -> str:
    protocol, _, version = raw.decode().strip().partition("\t")
    if protocol != expected or not version or not version.isprintable():
        raise ValueError("Unsupported javac helper")
    return version


def _decode(
    snapshot: Snapshot, sources: Mapping[str, bytes], raw: bytes, protocol: str = _PROTOCOL
) -> Batch:
    lines = raw.decode().splitlines()
    if not lines or lines[0] != f"{protocol}\t{snapshot.version}":
        raise ValueError("Unexpected javac helper or JDK")
    if len(lines) == 2 and lines[1].startswith("error\t"):
        raise ValueError(lines[1])
    if lines[-1] != "done":
        raise ValueError("Incomplete javac result")
    names = tuple(sources)
    texts = {name: data.decode() for name, data in sources.items()}

    def location(index: str, offset: str, name: str) -> Location:
        if not index.isdecimal() or int(index) >= len(names) or not offset.isdecimal():
            raise ValueError("Invalid javac position")
        file = names[int(index)]
        start = int(offset)
        end = start + len(name.encode("utf-16-le")) // 2
        loc = utf16_location(dict(file=file, start=start, end=end), texts, False)
        if sources[file][loc.start : loc.end] != name.encode():
            raise ValueError("Unexpected javac spelling")
        return loc

    batch: Batch = {}
    for line in lines[1:-1]:
        role, source, enclosing, caller, use, dest, position, name = line.split("\t")
        if role not in ("call", "declaration"):
            raise ValueError("Invalid javac role")
        owner = location(source, enclosing, caller)
        site = location(source, use, name)
        target = location(dest, position, name)
        key = site.file, site.start
        if key in batch:
            raise ValueError("Duplicate javac site")
        batch[key] = (Evidence(snapshot, site, cast(Role, role), name, (target,), owner),)
    return batch


def _trusted(root: Path, java: Path) -> None:
    if (
        not is_trusted(root)
        or root.resolve(strict=True) != root
        or java.resolve(strict=True) != java
        or java.is_relative_to(root)
    ):
        raise ValueError("Expected a trusted root and external JDK")


@dataclass(frozen=True, slots=True)
class JavacCalls:
    root: Path
    java: Path
    helper: bytes
    sources: tuple[str, ...]
    dependency: Path | None = None
    classpath: tuple[Path, ...] = ()
    gradle: GradleExport | None = None
    maven_release: int | None = None
    model: JavaBuild | None = None

    @property
    def _release(self) -> int | None:
        return self.gradle.release if self.gradle else self.maven_release

    @classmethod
    def from_gradle(
        cls, root: Path, java: Path, helper: bytes, task: str, export: Path, digest: str
    ) -> "JavacCalls":
        _trusted(root, java)
        record = GradleExport.load(root, java, task, export, digest)
        return cls(root, java, helper, record.sources, classpath=record.jars, gradle=record)

    def __post_init__(self) -> None:
        if self.model and (
            self.gradle
            or self.maven_release
            or self.dependency
            or self.model.sources != self.sources
            or self.model.jars != self.classpath
        ):
            raise ValueError("Java import changed")
        if self.gradle and (
            self.root != self.gradle.root
            or self.maven_release is not None
            or self.sources != self.gradle.sources
            or self.classpath != self.gradle.jars
            or self.dependency is not None
        ):
            raise ValueError("Gradle selection changed")
        if self.dependency is not None and self.classpath:
            raise ValueError("Supply dependency or classpath, not both")
        if not isinstance(self.classpath, tuple) or len(set(self.classpath)) != len(self.classpath):
            raise ValueError("Expected an ordered tuple of unique Java dependencies")

    @property
    def _protocol(self) -> str:
        return "synapse-javac/2" if self._release is not None else _PROTOCOL

    def _capture(
        self, folder: Path | None = None, *, before: str | None = None
    ) -> tuple[str, list[str]]:
        jars = self.classpath if self.dependency is None else (self.dependency,)
        identity = []
        copies = []
        for i, path in enumerate(jars):
            data = _file(path)
            digest = sha256(data).hexdigest()
            if self.model and digest != self.model.hashes[i]:
                raise ValueError("Java dependency changed")
            if self.gradle and digest != self.gradle.hashes[str(path)]:
                raise ValueError("Gradle dependency changed")
            identity.append((str(path), digest))
            if folder is not None:
                copy = folder / f"{i}.jar"
                copy.write_bytes(data)
                copies.append(str(copy))
        build = json.dumps(
            [self._protocol, sha256(self.helper).hexdigest(), self.sources, identity]
        )
        if self.model:
            build = json.dumps([build, self.model.digest])
        if self.maven_release is not None:
            build = json.dumps([build, self.maven_release])
        if self.gradle:
            revision = self.gradle.revision()
            if before is not None and before != revision:
                raise ValueError("Gradle inputs changed during capture")
            build = json.dumps([build, revision])
        return build, copies

    def inputs(self) -> tuple[str, dict[str, bytes]]:
        _trusted(self.root, self.java)
        if not self.sources or len(set(self.sources)) != len(self.sources):
            raise ValueError("Expected a nonempty unique Java source list")
        if self.model:
            self.model.check(self.root)
        before = None
        if self.gradle:
            before = self.gradle.revision()
            self.gradle.check()
        data = {}
        for name in self.sources:
            path = self.root / name
            if (
                path.suffix != ".java"
                or not path.is_relative_to(self.root)
                or path.relative_to(self.root).as_posix() != name
                or ".." in path.parts
            ):
                raise ValueError("Invalid Java source path")
            data[name] = _file(path)
            if self.gradle and sha256(data[name]).hexdigest() != self.gradle.hashes[str(path)]:
                raise ValueError("Gradle source changed")
        if self.model and sum(map(len, data.values())) > 8 * 1024 * 1024:
            raise ValueError("Java sources exceed 8 MiB")
        build, _ = self._capture(before=before)
        return build, data

    def _run(self, folder: Path, cancel: Event, *args: str) -> bytes | None:
        _trusted(self.root, self.java)
        (folder / "SynapseJavac.class").write_bytes(self.helper)
        if self._release is not None:
            args = ("--release", str(self._release), *args)
        return run_helper(
            "javac",
            [self.java],
            b"",
            cancel,
            "-cp",
            str(folder),
            "SynapseJavac",
            *args,
            env={"HOME": str(folder), "PATH": str(self.java.parent)},
        )

    def version(self) -> str:
        with TemporaryDirectory() as tmp:
            raw = self._run(Path(tmp), Event())
        return javac_version(raw or b"", self._protocol)

    def export(
        self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> tuple[Batch, frozenset[str]]:
        if cancel.is_set():
            return {}, frozenset()
        _trusted(self.root, self.java)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            build, jars = self._capture(folder)
            if tuple(sources) != self.sources or snapshot != Snapshot.capture(
                self.root,
                sources,
                provider="javac",
                version=snapshot.version,
                build=build,
                generation=snapshot.generation,
            ):
                raise ValueError("Java inputs changed before compilation")
            paths = []
            for index, (name, data) in enumerate(sources.items()):
                path = folder / str(index) / Path(name).name
                path.parent.mkdir()
                path.write_bytes(data)
                paths.append(str(path))
            if self.model:
                raw = self._run(
                    folder, cancel, "--model", str(self.model.stage(folder, jars, paths))
                )
            else:
                raw = self._run(folder, cancel, *(jars or [""]), *paths)
        if raw is None:
            return {}, frozenset()
        return _decode(snapshot, sources, raw, self._protocol), frozenset(sources)
