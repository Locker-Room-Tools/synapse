"""Admission of a host-pinned, completed Gradle JavaCompile export."""

import json
import os
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from stat import S_ISLNK
from typing import Any
from zipfile import BadZipFile, ZipFile

_FIELDS = {
    "task",
    "sources",
    "classpath",
    "hashes",
    "jdk",
    "javac",
    "runtime",
    "vendor",
    "language",
    "destination",
    "generated",
    "headers",
    "outputs",
    "clean",
    "options",
}


def _unique(items: list[tuple[str, Any]]) -> dict[str, Any]:
    values = dict(items)
    if len(values) != len(items):
        raise ValueError("Duplicate Gradle export field")
    return values


def _options(level: int, release: int | None) -> dict[str, object]:
    return dict(
        source=str(level),
        target=str(level),
        release=release,
        encoding="UTF-8",
        args=["-proc:none"],
        providers=0,
        processors=[],
        boot=[],
        sourcepath=[],
        fork=False,
        incremental=False,
        inferModules=False,
        debug=True,
        debugLevel=None,
        deprecation=False,
        warnings=True,
        verbose=False,
        failOnError=True,
        extensions=None,
    )


def _paths(values: object) -> tuple[Path, ...]:
    if not isinstance(values, list) or not all(isinstance(s, str) for s in values):
        raise ValueError("Expected Gradle path list")
    paths = tuple(map(Path, values))
    if len(set(paths)) != len(paths) or any(
        not p.is_absolute() or str(p) != s or p.resolve() != p
        for p, s in zip(paths, values, strict=True)
    ):
        raise ValueError("Expected unique canonical Gradle paths")
    return paths


def _read(path: Path, digest: str) -> bytes:
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Expected a regular Gradle input")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Gradle input changed")
    return raw


def _check_archive(archive: ZipFile, release: int | None) -> None:
    names: set[str] = set()
    manifest = "META-INF/MANIFEST.MF"
    for entry in archive.infolist():
        name = entry.filename
        if (
            name in names
            or name != entry.orig_filename
            or "\\" in name
            or any(part in ("", ".", "..") for part in name.removesuffix("/").split("/"))
        ):
            raise ValueError("Duplicate or invalid Gradle JAR path")
        names.add(name)
    multi = manifest in names
    if multi:
        if release is None or archive.getinfo(manifest).file_size > 8192:
            raise ValueError("Unsupported Gradle JAR manifest")
        raw = archive.read(manifest)
        fields: dict[bytes, bytes] = {}
        for line in raw.removesuffix(b"\r\n\r\n").split(b"\r\n"):
            key, _, value = line.partition(b": ")
            if not re.fullmatch(rb"[A-Za-z0-9_-]{1,70}: [ -~]+", line) or key.lower() in fields:
                raise ValueError("Invalid Gradle JAR manifest")
            fields[key.lower()] = value
        if (
            not raw.endswith(b"\r\n\r\n")
            or fields.get(b"manifest-version") != b"1.0"
            or fields.get(b"multi-release") != b"true"
            or b"class-path" in fields
        ):
            raise ValueError("Unsupported Gradle JAR manifest")
    for name in names:
        if name.endswith("/") or name == manifest:
            continue
        if name.endswith("module-info.class"):
            if multi and name == "META-INF/versions/9/module-info.class":
                continue
        elif name.upper().startswith("META-INF/"):
            if multi and re.fullmatch(r"META-INF/versions/(?:9|[1-9][0-9]+)/.+[.]class", name):
                continue
        elif name.endswith(".class"):
            continue
        raise ValueError("Unsupported Gradle JAR entry")


def _inventory(root: Path) -> list[str]:
    if (root / "src").is_symlink():
        raise ValueError("Linked Gradle source tree")
    names = []

    def fail(exc: OSError) -> None:
        raise exc

    for folder, dirs, files in (root / "src").walk(on_error=fail):
        relative = folder.relative_to(root).as_posix()
        for name in files + dirs:
            if S_ISLNK(os.lstat(os.path.join(folder, name)).st_mode):
                raise ValueError("Linked Gradle input")
            if name.endswith(".java"):
                names.append(f"{relative}/{name}")
    return sorted(names)


@dataclass(frozen=True, slots=True)
class GradleExport:
    root: Path
    path: Path
    digest: str
    runtime: str
    sources: tuple[str, ...]
    jars: tuple[Path, ...]
    hashes: dict[str, str]
    scripts: dict[str, str]
    inventory: list[str]
    release: int | None

    @classmethod
    def load(cls, root: Path, java: Path, task: str, path: Path, digest: str) -> "GradleExport":
        if path.is_relative_to(root) or not task.startswith(":") or not task[1:].isidentifier():
            raise ValueError("Expected external Gradle export and explicit task")
        record = json.loads(_read(path, digest).decode("utf-8"), object_pairs_hook=_unique)
        try:
            return cls._parse(root, java, task, path, digest, record)
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError("Malformed JavaCompile export") from exc

    @classmethod
    def _parse(
        cls, root: Path, java: Path, task: str, path: Path, digest: str, record: dict[str, Any]
    ) -> "GradleExport":
        data = record["data"]
        level = data["language"]
        release = data["options"]["release"]
        completed = record["completed"]
        if (
            set(record) != {"format", "root", "completed", "data", "scripts", "inventory"}
            or record["format"] != "synapse-gradle/1"
            or record["root"] != str(root)
            or not isinstance(completed, list)
            or not all(isinstance(item, str) for item in completed)
            or completed.count(task) != 1
            or set(data) != _FIELDS
            or data["task"] != task
            or data["clean"] is not True
            or type(level) is not int
            or (release is not None and (type(release) is not int or release != level))
            or data["runtime"].split(".")[0] != str(level)
            or not isinstance(data["vendor"], str)
            or not data["vendor"]
            or data["jdk"] != str(java.parent.parent)
            or java.name != "java"
            or java.parent.name != "bin"
            or data["javac"] != str(java.with_name("javac"))
            or not java.with_name("javac").is_file()
            or java.with_name("javac").is_symlink()
            or json.dumps(data["options"], sort_keys=True)
            != json.dumps(_options(level, release), sort_keys=True)
        ):
            raise ValueError("Unsupported or incomplete JavaCompile execution")
        outputs = _paths(data["outputs"])
        expected = {data[k] for k in ("destination", "generated", "headers")}
        expected.add(str(root / "build/tmp" / task[1:] / "previous-compilation-data.bin"))
        if (
            len(outputs) != 4
            or any(not p.is_relative_to(root / "build") for p in outputs)
            or set(map(str, outputs)) != expected
        ):
            raise ValueError("Incomplete JavaCompile outputs")
        sources, jars = _paths(data["sources"]), _paths(data["classpath"])
        names = tuple(p.relative_to(root).as_posix() for p in sources)
        if (
            not names
            or any(p.name == "module-info.java" for p in sources)
            or not set(names).issubset(record["inventory"])
            or any(p.suffix != ".jar" or p.is_relative_to(root / "build") for p in jars)
            or not isinstance(data["hashes"], dict)
            or not isinstance(record["scripts"], dict)
            or set(data["hashes"]) != set(map(str, sources + jars))
            or set(record["scripts"]) != {"settings.gradle", "build.gradle"}
        ):
            raise ValueError("Unsupported JavaCompile inputs")
        for jar in jars:
            if not jar.is_file():
                raise ValueError("Expected Gradle JAR")
            try:
                with ZipFile(jar) as archive:
                    _check_archive(archive, release)
            except (BadZipFile, RuntimeError) as exc:
                raise ValueError("Invalid Gradle JAR") from exc
        return cls(
            root,
            path,
            digest,
            data["runtime"],
            names,
            jars,
            data["hashes"],
            record["scripts"],
            record["inventory"],
            release,
        )

    def revision(self) -> str:
        """Observe replacements even when a host restores identical bytes."""
        if _inventory(self.root) != self.inventory:
            raise ValueError("Gradle source inventory changed")
        files = [self.path, *(self.root / name for name in self.scripts), *map(Path, self.hashes)]
        stamps = []
        for path in files:
            stat = path.stat()
            stamps.append(
                (stat.st_dev, stat.st_ino, stat.st_ctime_ns, stat.st_mtime_ns, stat.st_size)
            )
        return sha256(json.dumps([self.digest, stamps]).encode()).hexdigest()

    def check(self) -> None:
        _read(self.path, self.digest)
        for name, digest in self.scripts.items():
            _read(self.root / name, digest)
