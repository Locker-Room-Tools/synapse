"""Explicit Kotlin source sets with optional approved Java targets."""

import json
import os
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from functools import cache
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from zipfile import BadZipFile, ZipFile

from synapse.core.semantics.evidence import Evidence, Location, Snapshot, utf16_location
from synapse.core.semantics.jvm_build import JvmBuild, module_keys, save_outputs
from synapse.core.semantics.jvm_calls import functions, static_calls
from synapse.core.semantics.process import run_helper
from synapse.core.semantics.roslyn import UnsupportedInputs
from synapse.core.trust import is_trusted

type Batch = dict[tuple[str, int], tuple[Evidence, ...]]


def has_kotlin_declarations(plugin: Path) -> bool:
    marker = "META-INF/synapse-kotlin-declarations"
    try:
        with ZipFile(plugin) as jar:
            names = jar.namelist()
            if names.count("KotlinDeclarations.class") != 1:
                raise UnsupportedInputs("Expected one Kotlin declaration helper")
            if marker not in names:
                return False
            if (
                names.count(marker) == 1
                and jar.getinfo(marker).file_size == 2
                and jar.read(marker) == b"2\n"
            ):
                return True
    except BadZipFile as exc:
        raise UnsupportedInputs("Invalid Kotlin helper JAR") from exc
    raise UnsupportedInputs("Unsupported Kotlin declaration protocol")


def _digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _file(path: Path) -> bytes:
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Expected a canonical regular file")
    return path.read_bytes()


def _declarations(staged: Mapping[str, str], raw: bytes) -> dict[str, list[str]]:
    remaining = dict(staged)
    result: dict[str, list[str]] = {}
    rows: list[str] = []
    for line in raw.decode().splitlines():
        if len(staged) == 1 and not result:
            # The original single-source helper emits just the qualified name.
            path, owner = next(iter(staged)), line
        elif line.startswith("class\t"):
            _, path, owner = line.split("\t")
        elif rows and line.count("\t") == 2:
            rows.append(line)
            continue
        else:
            raise UnsupportedInputs("Missing Java source identity")
        source = remaining.pop(path, None)
        if source is None or "" in owner.split(".") or any(c in owner for c in "/\\\t"):
            raise UnsupportedInputs("Invalid Java source or class identity")
        rows = [owner]
        result[source] = rows
    if remaining:
        raise UnsupportedInputs("Incomplete Java source set")
    return result


def _decode(
    snap: Snapshot,
    sources: Mapping[str, bytes],
    callers: Mapping[str, str],
    classes: Mapping[str, tuple[list[str], str, str]],
    raw: bytes,
) -> Batch:
    lines = raw.decode().splitlines()
    protocol = "synapse-kotlin/1" if len(callers) == 1 else "synapse-kotlin/2"
    if not classes:
        protocol = "synapse-kotlin/sources/1"
    if len(lines) < 3 or lines[0] != protocol or lines[-1] != "done":
        raise UnsupportedInputs("Missing or incomplete Kotlin IR")
    texts = {name: data.decode() for name, data in sources.items()}

    def token(file: str, start: int, name: str) -> Location:
        end = start + len(name.encode("utf-16-le")) // 2
        loc = utf16_location(dict(file=file, start=start, end=end), texts, False)
        if not name or sources[file][loc.start : loc.end] != name.encode():
            raise ValueError("Incorrect compiler position")
        return loc

    @cache
    def names(file: str) -> dict[int, Location]:
        return {
            child.start_byte: loc
            for node, loc in functions(file, sources[file])
            for child in node.children
            if child.type == "fun"
        }

    def function(file: str, begin: int, name: str) -> Location:
        start = utf16_location(dict(file=file, start=begin, end=begin + 1), texts, False).start
        loc = names(file).get(start)
        if not loc or sources[file][loc.start : loc.end] != name.encode():
            raise ValueError("Expected a Kotlin function declaration")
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
        if classes:
            name, begin, end, pos, stop, target, param, path, digest = fields
            found = targets.get((target, param))
            if found is None or (path, digest) != found[1:]:
                raise UnsupportedInputs("Unverified JVM origin or signature")
            dest = found[0]
            symbol = f"{target}({param})"
            callee = target.rsplit(".", 1)[-1]
        else:
            name, begin, end, pos, stop, callee, path, offset = fields
            if path not in callers:
                raise UnsupportedInputs("Unapproved Kotlin target")
            dest = function(callers[path], int(offset), callee)
            symbol = callee
        if not int(begin) < int(pos) < int(stop) <= int(end):
            raise ValueError("Invalid IR span")
        owner = function(caller, int(begin), name)
        site = token(caller, int(pos), callee)
        if (caller, site.start) in batch:
            raise ValueError("Duplicate Kotlin site")
        batch[caller, site.start] = (Evidence(snap, site, "call", symbol, (dest,), owner),)
    if remaining or not batch:
        raise UnsupportedInputs("Incomplete Kotlin file set or no IR calls")
    return batch


@dataclass(frozen=True, slots=True)
class KotlinJavaBuild:
    classpath: tuple[Path, ...]
    release: int
    parameters: bool = False


@dataclass(frozen=True, slots=True)
class KotlinCalls:
    root: Path
    java: Path
    home: Path
    plugin: Path
    plugin_sha256: str
    caller: str
    source: str = ""
    source_sha256: str = ""
    classpath: tuple[Path, ...] = ()
    origin: Path | None = None
    archive_sha256: str = ""
    extra_callers: tuple[str, ...] = ()
    extra_sources: tuple[tuple[str, str], ...] = ()
    java_dependencies: tuple[tuple[Path, str], ...] = ()
    secondary_origin: tuple[Path, str, tuple[str, ...]] | None = None
    secondary_depends_on_primary: bool = False
    java_builds: tuple[KotlinJavaBuild, KotlinJavaBuild] | None = None
    model: JvmBuild | None = None

    @property
    def callers(self) -> tuple[str, ...]:
        return (self.caller, *self.extra_callers)

    @property
    def approvals(self) -> tuple[tuple[str, str], ...]:
        if self.origin is None:
            return ()
        return ((self.source, self.source_sha256), *self.extra_sources)

    def _trusted(self) -> None:
        if not is_trusted(self.root) or self.root.resolve(strict=True) != self.root:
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

    def _capture(
        self, folder: Path | None = None, *, verify: bool = False
    ) -> tuple[str, dict[str, bytes], list[Path]]:
        self._trusted()
        if self.model:
            self.model.check(self.root)
            if (
                self.model.language != "kotlin"
                or self.origin is not None
                or self.callers != self.model.sources
                or self.classpath != self.model.jars
            ):
                raise ValueError("Kotlin build inputs changed")
        if self.origin is None:
            if (
                self.source
                or self.source_sha256
                or self.archive_sha256
                or (self.classpath and not self.model)
                or self.extra_sources
                or self.java_dependencies
                or self.secondary_origin
                or self.java_builds
                or self.secondary_depends_on_primary
            ):
                raise ValueError("Kotlin-only builds cannot include Java inputs")
        elif (
            not isinstance(self.classpath, tuple)
            or self.origin not in self.classpath
            or len(set(self.classpath)) != len(self.classpath)
        ):
            raise ValueError("Expected a unique ordered classpath including the origin")
        if (
            not isinstance(self.extra_callers, tuple)
            or not isinstance(self.extra_sources, tuple)
            or (self.origin is not None and len(self.extra_callers) >= 8)
            or len(self.extra_sources) >= 8
            or any(not isinstance(item, tuple) or len(item) != 2 for item in self.extra_sources)
        ):
            raise ValueError("Expected up to eight Kotlin files and eight Java approvals")
        if not isinstance(self.java_dependencies, tuple) or any(
            not isinstance(item, tuple) or len(item) != 2 for item in self.java_dependencies
        ):
            raise ValueError("Expected immutable Java dependency approvals")
        if not isinstance(self.secondary_depends_on_primary, bool) or (
            self.secondary_depends_on_primary and self.secondary_origin is None
        ):
            raise ValueError("A one-way build requires two target archives")
        origins = {self.origin: self.archive_sha256}
        identity: str | tuple[str, str, str, tuple[str, ...]] = str(self.origin)
        if self.secondary_origin is not None:
            if not isinstance(self.secondary_origin, tuple) or len(self.secondary_origin) != 3:
                raise ValueError("Expected a second archive, digest and source names")
            other, pin, owned = self.secondary_origin
            if (
                other == self.origin
                or other not in self.classpath
                or not isinstance(owned, tuple)
                or not owned
                or len(set(owned)) != len(owned)
                or not set(owned).issubset(dict(self.extra_sources))
            ):
                raise ValueError("Expected a distinct second archive owning approved extra sources")
            origins[other] = pin
            identity = (str(self.origin), str(other), pin, owned)
        if (self.java_dependencies or self.secondary_origin) and tuple(
            p for p, _ in self.java_dependencies
        ) != tuple(p for p in self.classpath if p not in origins):
            raise ValueError("Expected approvals in classpath order excluding target archives")
        approved = dict(self.java_dependencies)
        if self.java_builds is not None:
            if (
                not self.secondary_depends_on_primary
                or not isinstance(self.java_builds, tuple)
                or len(self.java_builds) != 2
            ):
                raise ValueError("Expected primary and secondary settings for a one-way build")
            for i, task in enumerate(self.java_builds):
                if (
                    not isinstance(task, KotlinJavaBuild)
                    or type(task.release) is not int
                    or task.release < 1
                    or not isinstance(task.parameters, bool)
                    or not isinstance(task.classpath, tuple)
                    or len(set(task.classpath)) != len(task.classpath)
                    or (self.origin in task.classpath) != (i == 1)
                    or any(p != self.origin and p not in approved for p in task.classpath)
                ):
                    raise ValueError("Invalid Java task settings or unapproved classpath")
        if len(set(self.callers)) != len(self.callers):
            raise ValueError("Duplicate Kotlin caller")
        sources = {}
        remaining = 8 * 1024 * 1024
        for name, suffix in [
            *((p, ".java" if self.model and p.endswith(".java") else ".kt") for p in self.callers),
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
            if self.origin is None:
                remaining -= (self.root / path).lstat().st_size
                if remaining < 0:
                    raise ValueError("Kotlin sources exceed 8 MiB")
            sources[name] = _file(self.root / path)
        plugin = _file(self.plugin)
        plugin_hash = _digest(plugin)
        verify = verify or folder is not None
        if verify and (
            plugin_hash != self.plugin_sha256
            or any(_digest(sources[name]) != expected for name, expected in self.approvals)
        ):
            raise UnsupportedInputs("Unapproved plugin or Java source")
        if folder is not None:
            (folder / "plugin.jar").write_bytes(plugin)
        jars = []
        copies = []
        origin_entries: set[str] = set()
        dependency_entries: set[str] = set()
        for i, path in enumerate(self.classpath):
            content = _file(path)
            checksum = _digest(content)
            jars.append((str(path), checksum))
            if not verify:
                continue
            if self.model and checksum != self.model.hashes[i]:
                raise UnsupportedInputs("Kotlin dependency changed")
            if path in origins and checksum != origins[path]:
                raise UnsupportedInputs("Unapproved Java archive")
            if path in approved and checksum != approved[path]:
                raise UnsupportedInputs("Unapproved Java dependency")
            if folder is None:
                continue
            copy = folder / f"{i}.jar"
            copy.write_bytes(content)
            if self.model:
                copies.append(copy)
                continue
            with ZipFile(copy) as archive:
                names = [e.filename for e in archive.infolist() if not e.is_dir()]
                if len(names) != len(set(names)) or any(not n.endswith(".class") for n in names):
                    raise UnsupportedInputs("Expected class-only JARs")
                if path in origins and (approved or self.secondary_origin):
                    if not origin_entries.isdisjoint(names):
                        raise UnsupportedInputs("Duplicate class across target archives")
                    origin_entries.update(names)
                elif approved:
                    dependency_entries.update(names)
            copies.append(copy)
        if origin_entries & dependency_entries:
            raise UnsupportedInputs("Java dependency overlaps the target archive")
        mode: object = ["one-way", identity] if self.secondary_depends_on_primary else identity
        if self.model:
            mode = self.model.digest
            if len(self.model.units) > 1:
                tools = [
                    self.java,
                    self.java.parent.parent / "lib/modules",
                    self.home / "build.txt",
                    *sorted((self.home / "lib").glob("*.jar")),
                ]
                mode = [
                    mode,
                    [
                        (p.name, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
                        for p in tools
                        for st in [p.stat()]
                    ],
                ]
        if self.java_builds:
            mode = [
                mode,
                [
                    (list(map(str, task.classpath)), task.release, task.parameters)
                    for task in self.java_builds
                ],
            ]
        build = json.dumps(
            [
                str(self.java),
                str(self.home),
                plugin_hash,
                mode,
                jars,
                [(str(path), pin) for path, pin in self.java_dependencies],
            ]
        )
        return build, sources, copies

    def inputs(self, *, verify: bool = False) -> tuple[str, dict[str, bytes]]:
        build, sources, _ = self._capture(verify=verify)
        return build, sources

    def export(
        self,
        snap: Snapshot,
        sources: Mapping[str, bytes],
        cancel: Event,
        artifacts: dict[str, tuple[tuple[str, bytes], ...]] | None = None,
    ) -> Batch:
        if cancel.is_set():
            return {}
        with TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            build, data, copies = self._capture(folder)
            if data != sources or snap != Snapshot.capture(
                self.root,
                data,
                provider="jvm-bytecode" if self.model and self.model.mixed else "kotlinc",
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
                if cancel.is_set():
                    return None
                self._trusted()
                return run_helper(
                    "kotlinc",
                    [self.java],
                    b"",
                    cancel,
                    *args,
                    env={"HOME": str(folder), "PATH": str(self.java.parent)},
                )

            lib = self.home / "lib"
            compiler = (
                "-cp",
                str(lib / "*"),
                "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler",
                "-kotlin-home",
                str(self.home),
                "-no-stdlib",
                "-no-reflect",
                "-classpath",
            )
            if self.model and (len(self.model.units) > 1 or self.model.mixed):
                staged_paths = {v: k for k, v in callers.items()}
                outputs = []
                keys = module_keys(self.model, snap.build, dict(snap.hashes))
                for i, unit in enumerate(self.model.units):
                    destination = str(folder / f"m{i}")
                    outputs.append(destination)
                    if cancel.is_set():
                        return {}
                    if artifacts is not None and keys[i] in artifacts:
                        for name, content in artifacts[keys[i]]:
                            if Path(name).is_absolute() or ".." in Path(name).parts:
                                raise ValueError("Invalid JVM output path")
                            target = Path(destination) / name
                            target.parent.mkdir(parents=True, exist_ok=True)
                            with target.open("xb") as stream:
                                stream.write(content)
                        continue
                    cp = [
                        str(copies[int(ref[1:])]) if ref.startswith("j") else str(folder / ref)
                        for ref in unit.classpath
                    ]
                    java = [staged_paths[n] for n in unit.sources if n.endswith(".java")]
                    if unit.option == "-jvm-target" and (
                        run(
                            *compiler,
                            os.pathsep.join(cp) or destination,
                            "-jvm-target",
                            unit.level,
                            "-d",
                            destination,
                            *(staged_paths[n] for n in unit.sources),
                        )
                        is None
                    ):
                        return {}
                    if java:
                        option = "-source" if unit.option == "-jvm-target" else unit.option
                        if (
                            run(
                                "-m",
                                "jdk.compiler/com.sun.tools.javac.Main",
                                "-proc:none",
                                "-g",
                                "-encoding",
                                "UTF-8",
                                option,
                                unit.level,
                                "-classpath",
                                os.pathsep.join([destination, *cp]),
                                "-d",
                                destination,
                                *java,
                            )
                            is None
                        ):
                            return {}
                raw = run(
                    "-cp", os.pathsep.join([str(jar), str(lib / "*")]), "SynapseBytecode", *outputs
                )
                if raw is None:
                    return {}
                batch = static_calls(snap, data, self.model, copies, raw)
                if artifacts is not None and not cancel.is_set():
                    save_outputs(folder, keys, artifacts)
                return batch

            staged_jars = dict(zip(self.classpath, copies, strict=True))
            owners = {name: self.origin for name, _ in self.approvals if self.origin is not None}
            dependencies = [path for path, _ in self.java_dependencies]
            jobs = [(list(owners), dependencies)] if owners else []
            if not has_kotlin_declarations(jar):
                if dependencies or self.secondary_origin:
                    raise UnsupportedInputs(
                        "Rebuild and approve Kotlin helper for Java dependencies or two archives"
                    )
                jobs = [([name], []) for name in owners]
            elif self.secondary_origin:
                other, _, owned = self.secondary_origin
                owners.update(dict.fromkeys(owned, other))
                if self.secondary_depends_on_primary:
                    primary = [name for name in owners if owners[name] == self.origin]
                    jobs = [
                        (primary, dependencies),
                        (list(owned), [p for p in self.classpath if p != other]),
                    ]
            classes = {}
            for i, (names, paths) in enumerate(jobs):
                staged = {str(stage(name)): name for name in names}
                out = folder / f"classes{i}"
                out.mkdir()
                settings = self.java_builds[i] if self.java_builds else None
                args = [
                    str(staged_jars[path]) for path in (settings.classpath if settings else paths)
                ]
                if args:
                    args.append("--")
                if settings:
                    args.extend(("--release", str(settings.release)))
                    if settings.parameters:
                        args.append("-parameters")
                decl = run("-cp", str(jar), "KotlinDeclarations", *args, *staged, str(out))
                if decl is None:
                    return {}
                with ExitStack() as stack:
                    archives: dict[Path, ZipFile] = {}
                    for source, rows in _declarations(staged, decl).items():
                        if cancel.is_set():
                            return {}
                        selected = staged_jars[owners[source]]
                        if selected not in archives:
                            archives[selected] = stack.enter_context(ZipFile(selected))
                        archive = archives[selected]
                        member = rows[0].replace(".", "/") + ".class"
                        binary = _file(out / member)
                        if member not in archive.namelist() or archive.read(member) != binary:
                            raise UnsupportedInputs("Java class differs from the controlled build")
                        classes[source] = (rows, f"{selected}!/{member}", _digest(binary))
            raw = run(
                *(["-Dsynapse.kotlin.sources=true"] if self.origin is None else []),
                *compiler,
                os.pathsep.join(
                    map(str, copies if self.model else (*copies, lib / "kotlin-stdlib.jar"))
                ),
                *(["-jvm-target", self.model.units[0].level] if self.model else []),
                f"-Xplugin={jar}",
                "-d",
                str(folder / "out"),
                *callers,
            )
            if raw is None:
                return {}
            return _decode(snap, data, callers, classes, raw)
