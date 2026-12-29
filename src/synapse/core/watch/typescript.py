"""Compiler-selected inputs for trusted POSIX roots above the whole-tree byte cap."""

import os
import stat
from collections.abc import Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from synapse.core.semantics import Snapshot, TypeScriptCalls
from synapse.core.watch.semantic import Batch, InputsPending, SemanticWorkspace

TS_CONFIGS = TypeScriptCalls.CONFIGS
TS_INPUTS = (*TypeScriptCalls.SOURCE_SUFFIXES, ".json")
TS_LANGUAGES = TypeScriptCalls.LANGUAGES
MAX_BYTES = 8 * 1024 * 1024
type Stamp = tuple[int, int, int, int, int]


def conflicting_config(name: str, manifest: str, *, nested: bool, dependency: bool) -> bool:
    if name not in TS_CONFIGS or (dependency and name == "jsconfig.json"):
        return False
    return nested or name != manifest


def unsupported_source(name: str) -> bool:
    return name.endswith((".mts", ".cts", ".jsx", ".mjs", ".cjs"))


class NestedConfig(ValueError):
    """Only whole-tree capture can validate a referenced TypeScript project."""


class EntryLimit(ValueError):
    """Whole-tree mode counts only captured files, discovery counts every name."""


def stamp(info: os.stat_result) -> Stamp:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def opened(path: Path, *, directory: bool = False) -> Iterator[int]:
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Invalid path")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open("/", flags | os.O_DIRECTORY)
    try:
        for i, part in enumerate(path.parts[1:], 1):
            folder = directory or i < len(path.parts) - 1
            child = os.open(part, flags | (os.O_DIRECTORY if folder else 0), dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


@dataclass(slots=True)
class Project:
    root: Path
    tree: dict[str, bool]
    stamps: dict[str, Stamp]
    manifest: str

    def exceeds_capture_limit(self) -> bool:
        return (
            sum(
                info[2]
                for name, info in self.stamps.items()
                if name.endswith(TS_INPUTS) or "node_modules" in name.split("/")[:-1]
            )
            > MAX_BYTES
        )

    @classmethod
    def scan(
        cls, root: Path, manifest: str = "tsconfig.json", *, paired: bool = False
    ) -> "Project":
        names: dict[str, bool] = {}
        stamps: dict[str, Stamp] = {}
        pending = [root]
        manifests = set()
        dependency = False
        while pending:
            parent = pending.pop()
            with opened(parent, directory=True) as fd, os.scandir(fd) as entries:
                for item in entries:
                    if len(names) >= 2048:
                        raise EntryLimit("TypeScript entry limit")
                    name = item.name
                    path = parent / name
                    relative = path.relative_to(root)
                    key = relative.as_posix()
                    info = item.stat(follow_symlinks=False)
                    names[key] = stat.S_ISDIR(info.st_mode)
                    if names[key]:
                        if name != ".git":
                            pending.append(path)
                        continue
                    if not stat.S_ISREG(info.st_mode):
                        raise ValueError("Linked or special input")
                    stamps[key] = stamp(info)
                    if parent == root and (
                        name in {*TS_CONFIGS, "go.mod", "Cargo.toml", "pyrightconfig.json"}
                        or path.suffix == ".csproj"
                    ):
                        manifests.add(name)
                    in_package = "node_modules" in relative.parts[:-1]
                    if conflicting_config(
                        name, manifest, nested=parent != root, dependency=in_package
                    ):
                        raise NestedConfig("Nested or ambiguous project")
                    if in_package:
                        dependency = True
                    elif unsupported_source(name):
                        raise ValueError("Unsupported TypeScript source")
        if (
            manifest not in manifests
            or (not paired and len(manifests) != 1)
            or (dependency and "package.json" not in stamps)
        ):
            raise ValueError("Missing or ambiguous TypeScript project boundary")
        if sum(stamps[n][2] for n in (manifest, "package.json") if n in stamps) > MAX_BYTES:
            raise ValueError("TypeScript configuration exceeds capture limit")
        return cls(root, names, stamps, manifest)

    def read(self, name: str, remaining: int) -> bytes:
        if self.tree.get(name) is not False or name not in self.stamps:
            raise ValueError("Unknown input")
        expected = self.stamps[name]
        if expected[2] > remaining:
            raise ValueError("Content limit")
        path = self.root / name
        with opened(path) as fd:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or stamp(info) != expected:
                raise ValueError("Changed or linked input")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read(expected[2] + 1)
            if len(raw) != expected[2] or stamp(os.fstat(fd)) != expected:
                raise ValueError("Changed during read")
        with opened(path) as check:
            if stamp(os.fstat(check)) != expected:
                raise ValueError("Replaced during read")
        return raw


type Capture = tuple[dict[str, bytes], bytes]


def _discover(query: TypeScriptCalls, project: Project, cancel: Event) -> Capture:
    sources: dict[str, bytes] = {}
    remaining = MAX_BYTES

    def read(name: str) -> str:
        nonlocal remaining
        if name in sources or cancel.is_set():
            raise ValueError("Repeated or cancelled input")
        try:
            raw = project.read(name, remaining)
        except OSError as exc:
            raise ValueError("Cannot read selected TypeScript input") from exc
        sources[name] = raw
        remaining -= len(raw)
        return raw.decode()

    try:
        result = query.discover(project.root, project.tree, read, cancel)
    except (OSError, EOFError, RuntimeError):
        if cancel.wait(0.25):
            raise
        sources.clear()
        remaining = MAX_BYTES
        result = query.discover(project.root, project.tree, read, cancel)
    if result is None or project.manifest not in sources:
        raise ValueError("Incomplete discovery")
    return sources, result


@dataclass(slots=True)
class _Job:
    project: Project
    cancel: Event
    future: Future[Capture]


class TypeScriptWorkspace(SemanticWorkspace):
    """Reuse the semantic monitor's publication checks after background discovery."""

    def __init__(
        self,
        root: Path,
        query: TypeScriptCalls,
        manifest: str = "tsconfig.json",
        *,
        paired: bool = False,
    ) -> None:
        super().__init__(
            root,
            provider="TypeScript",
            version=query.VERSION,
            path_languages=TS_LANGUAGES,
            inputs=self._capture,
            produce=self._decode,
        )
        self._manifest = manifest
        self._paired = paired
        self._query = query
        self._job: _Job | None = None
        self._pool: ThreadPoolExecutor

    def _discard(self) -> None:
        if self._job:
            self._job.cancel.set()
            self._job.future.cancel()
            self._job = None

    def invalidate(self) -> None:
        with self._lock:
            self._discard()
            self._withdraw()

    def _monitor(self, stop: Event, events: bool) -> None:
        with ThreadPoolExecutor(max_workers=1) as pool:
            self._pool = pool
            try:
                super()._monitor(stop, events)
            finally:
                self.invalidate()

    def _capture(self) -> tuple[str, dict[str, bytes]]:
        try:
            current = Project.scan(self.root, self._manifest, paired=self._paired)
            job = self._job
            if job is None and not self._running:
                # The single-use CLI host has no discovery thread.
                result: Future[Capture] = Future()
                result.set_result(_discover(self._query, current, self._cancel))
                self._job = job = _Job(current, self._cancel, result)
            if job is None:
                cancel = Event()
                self._job = _Job(
                    current, cancel, self._pool.submit(_discover, self._query, current, cancel)
                )
            elif current.tree != job.project.tree:
                raise ValueError("TypeScript membership changed")
            elif not job.future.done() or job.future.exception() is not None:
                if current.stamps != job.project.stamps:
                    raise ValueError("TypeScript inputs changed during discovery")
            else:
                sources, _ = job.future.result()
                for name, raw in sources.items():
                    if job.project.read(name, len(raw)) != raw:
                        raise ValueError("TypeScript source changed")
                return self._manifest, sources
        except Exception:
            self._discard()
            raise
        if job and job.future.done() and job.future.exception() is not None:
            raise ValueError("TypeScript discovery failed") from job.future.exception()
        raise InputsPending

    def _decode(
        self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> tuple[Batch, frozenset[str] | None]:
        job = self._job
        if cancel.is_set() or not job or not job.future.done():
            return {}, None
        captured, result = job.future.result()
        if captured != sources:
            raise ValueError("Superseded TypeScript capture")
        texts = {name: raw.decode() for name, raw in sources.items()}
        return self._query.decode_export(snapshot, sources, texts, result)
