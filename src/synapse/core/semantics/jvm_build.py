"""Private, workspace-bound snapshots of offline JVM build imports."""

import json
import os
from dataclasses import dataclass
from graphlib import TopologicalSorter
from hashlib import sha256
from pathlib import Path

from synapse.core.workspace import data_root


def model_path(root: Path) -> Path:
    return data_root() / "backends/java/projects" / sha256(os.fsencode(root)).hexdigest()


def inventory(root: Path) -> str:
    """Source contents are live. Membership and build configuration require a new import."""
    entries: dict[str, str] = {}
    remaining = 100_000

    def fail(error: OSError) -> None:
        raise error

    for folder, dirs, files in root.walk(on_error=fail):
        remaining -= len(dirs) + len(files)
        if remaining < 0:
            raise ValueError("JVM import inventory exceeds 100,000 entries")
        dirs[:] = [d for d in dirs if d not in {".git", ".gradle", "target", "build"}]
        for name in files:
            path = folder / name
            if name.endswith((".java", ".kt")) and "buildSrc" not in path.parts:
                entries[str(path)] = ""
            elif name.endswith(
                (".gradle", ".kts", ".toml", ".properties", ".lockfile", ".java", ".kt", ".groovy")
            ) or name in {"pom.xml", "maven.config", "jvm.config", "extensions.xml"}:
                if (
                    path.resolve(strict=True) != path
                    or not path.is_file()
                    or path.stat().st_size > 2**20
                ):
                    raise ValueError("Unsupported JVM build descriptor")
                entries[str(path)] = sha256(path.read_bytes()).hexdigest()
    return sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class JvmUnit:
    option: str
    level: str
    classpath: tuple[str, ...]
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class JvmBuild:
    tool: str
    digest: str
    inventory: str
    units: tuple[JvmUnit, ...]
    jars: tuple[Path, ...]
    hashes: tuple[str, ...]

    @property
    def language(self) -> str:
        return "kotlin" if any(u.option == "-jvm-target" for u in self.units) else "java"

    @property
    def mixed(self) -> bool:
        return self.language == "kotlin" and any(p.endswith(".java") for p in self.sources)

    @property
    def sources(self) -> tuple[str, ...]:
        return tuple(path for unit in self.units for path in unit.sources)

    def check(self, root: Path) -> None:
        path = model_path(root)
        if (
            path.resolve(strict=True) != path
            or sha256(path.read_bytes()).hexdigest() != self.digest
            or inventory(root) != self.inventory
        ):
            raise ValueError("JVM build changed. Repeat backend install with --project.")

    def stage(self, folder: Path, jars: list[str], paths: list[str]) -> Path:
        lines = []
        start = 0
        for index, unit in enumerate(self.units):
            stop = start + len(unit.sources)
            cp = [
                jars[int(ref[1:])] if ref.startswith("j") else str(folder / ref)
                for ref in unit.classpath
            ]
            lines.append(
                "\t".join(
                    [
                        str(folder / f"m{index}"),
                        unit.option,
                        unit.level,
                        *cp,
                        "",
                        *paths[start:stop],
                    ]
                )
            )
            start = stop
        model = folder / "model"
        model.write_text("\n".join(lines), encoding="utf-8")
        return model


def read_build(root: Path, raw: bytes) -> JvmBuild:
    try:
        tool, stamp, records, hashes = json.loads(raw)
        if tool not in ("Gradle", "Maven") or not records or not isinstance(hashes, dict):
            raise ValueError("Invalid JVM model")
        outputs: dict[str, int] = {}
        modules: dict[int, JvmUnit] = {}
        for index, rows in enumerate(records):
            dest, alias, level, mode, *inputs = rows
            if not all(isinstance(s, str) and s.isprintable() for s in rows):
                raise ValueError("Invalid JVM compiler input")
            if (
                mode not in ("source", "release", "kotlin")
                or not level.removeprefix("1.").isdecimal()
            ):
                raise ValueError("Unsupported JVM target")
            split = inputs.index("")
            members = tuple(sorted(inputs[split + 1 :]))
            if not members:
                continue
            for name in {dest, alias}:
                if (
                    not Path(name).is_relative_to(root)
                    or name in outputs
                    or ".." in Path(name).parts
                ):
                    raise ValueError("Ambiguous JVM output")
                outputs[name] = index
            modules[index] = JvmUnit(
                {"source": "-source", "release": "--release", "kotlin": "-jvm-target"}[mode],
                level,
                tuple(inputs[:split]),
                members,
            )
        order = TopologicalSorter(
            {i: {outputs[p] for p in u.classpath if p in outputs} for i, u in modules.items()}
        )
        refs: dict[str, str] = {}
        jars: list[Path] = []
        units: list[JvmUnit] = []
        seen: set[str] = set()
        budget = 8 * 1024 * 1024
        for i in order.static_order():
            unit = modules[i]
            sources = []
            for name in unit.sources:
                path = Path(name)
                if (
                    name in seen
                    or path.resolve(strict=True) != path
                    or path.suffix
                    not in ((".kt", ".java") if unit.option == "-jvm-target" else (".java",))
                    or path.name == "module-info.java"
                    or not path.is_file()
                ):
                    raise ValueError("Invalid or shared JVM source")
                relative = path.relative_to(root)
                if {"target", "build", ".git", ".gradle"} & set(relative.parts):
                    raise ValueError("Generated JVM sources require a new build")
                seen.add(name)
                budget -= path.stat().st_size
                sources.append(relative.as_posix())
            for name in unit.classpath:
                if name not in refs:
                    path = Path(name)
                    if (
                        path.suffix != ".jar"
                        or path.resolve(strict=True) != path
                        or not path.is_file()
                    ):
                        raise ValueError("Expected a reactor output or a dependency JAR")
                    refs[name] = f"j{len(jars)}"
                    jars.append(path)
            refs.update({key: f"m{len(units)}" for key, v in outputs.items() if v == i})
            units.append(
                JvmUnit(
                    unit.option, unit.level, tuple(refs[p] for p in unit.classpath), tuple(sources)
                )
            )
        if not units or budget < 0:
            raise ValueError("Expected main JVM sources within 8 MiB")
        return JvmBuild(
            tool,
            sha256(raw).hexdigest(),
            stamp,
            tuple(units),
            tuple(jars),
            tuple(hashes[str(p)] for p in jars),
        )
    except (TypeError, KeyError, AttributeError, RecursionError) as exc:
        raise ValueError("Invalid JVM build import") from exc


def module_keys(model: JvmBuild, build: str, hashes: dict[str, str]) -> list[str]:
    """Propagate changes through the imported classpath in compilation order."""
    base = sha256(build.encode()).digest()
    keys: list[str] = []
    for i, unit in enumerate(model.units):
        parents = [keys[int(ref[1:])] for ref in unit.classpath if ref.startswith("m")]
        inputs = json.dumps([i, [hashes[name] for name in unit.sources], parents])
        keys.append(sha256(base + inputs.encode()).hexdigest())
    return keys


def save_outputs(
    folder: Path, keys: list[str], artifacts: dict[str, tuple[tuple[str, bytes], ...]]
) -> None:
    """Keep a single bounded generation, including Kotlin module metadata."""
    remaining = 16 * 1024 * 1024
    entries = 8192
    for old in artifacts.keys() - set(keys):
        del artifacts[old]
    for i, key in enumerate(keys):
        if key in artifacts:
            remaining -= sum(len(data) for _, data in artifacts[key])
            entries -= len(artifacts[key])
        else:
            root = folder / f"m{i}"
            files = []
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                remaining -= path.stat().st_size
                entries -= 1
                if remaining < 0 or entries < 0:
                    break
                files.append((path.relative_to(root).as_posix(), path.read_bytes()))
            artifacts[key] = tuple(files)
        if remaining < 0 or entries < 0:
            artifacts.clear()
            return
