"""Broker project reads for a trusted POSIX TypeScript compiler experiment."""

import json
import os
import stat
import subprocess
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Timer
from typing import Any

from research.navigation.inputs40 import MANIFEST, Tree, inventory
from synapse.core.semantics import TypeScriptCalls

MAX_BYTES = 8 * 1024 * 1024
HELPER = Path(__file__).with_suffix(".cjs").resolve()
type Stamp = tuple[int, int, int, int, int]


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
    tree: Tree
    stamps: dict[str, Stamp]

    @classmethod
    def scan(cls, root: Path) -> "Project":
        stamps: dict[str, Stamp] = {}

        @contextmanager
        def scan(parent: Path) -> Iterator[Iterator[os.DirEntry[str]]]:
            with opened(parent, directory=True) as fd, os.scandir(fd) as entries:

                def checked() -> Iterator[os.DirEntry[str]]:
                    for item in entries:
                        name = (parent / item.name).relative_to(root).as_posix()
                        info = item.stat(follow_symlinks=False)
                        if stat.S_ISREG(info.st_mode):
                            stamps[name] = stamp(info)
                        elif not stat.S_ISDIR(info.st_mode):
                            raise ValueError("Linked or special input")
                        yield item

                yield checked()

        return cls(root, inventory(root, scan=scan), stamps)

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


@dataclass(slots=True)
class Capture:
    sources: dict[str, bytes]
    report: dict[str, Any]


def discover(query: TypeScriptCalls, project: Project) -> Capture:
    for tool in (query.node, query.compiler, HELPER):
        if not tool.is_absolute() or tool.resolve(strict=True).is_relative_to(project.root):
            raise ValueError("Expected external tools")
    sources: dict[str, bytes] = {}
    remaining = MAX_BYTES
    request = dict(root=project.root.as_posix(), version=query.VERSION, tree=project.tree)
    with subprocess.Popen(
        [query.node, HELPER, query.compiler],
        cwd=HELPER.parent,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        assert proc.stdin and proc.stdout
        timeout = Timer(30, proc.kill)
        timeout.start()
        try:
            proc.stdin.write(json.dumps(request).encode() + b"\n")
            proc.stdin.flush()
            while True:
                line = proc.stdout.readline(MAX_BYTES + 1)
                if not line.endswith(b"\n"):
                    raise ValueError("Incomplete compiler response")
                message = json.loads(line)
                if "read" not in message:
                    if proc.wait() or MANIFEST not in sources:
                        raise ValueError("Incomplete discovery")
                    return Capture(sources, message)
                name = message["read"]
                if name in sources:
                    raise ValueError("Repeated read")
                raw = project.read(name, remaining)
                remaining -= len(raw)
                sources[name] = raw
                proc.stdin.write(json.dumps(raw.decode()).encode() + b"\n")
                proc.stdin.flush()
        finally:
            timeout.cancel()
            if proc.poll() is None:
                proc.kill()


@dataclass(slots=True)
class Inputs:
    root: Path
    pool: ThreadPoolExecutor
    query: TypeScriptCalls
    project: Project | None = None
    job: Future[Capture] | None = None
    attempts: int = 0

    def __call__(self) -> tuple[str, dict[str, bytes]]:
        # The monitor serializes checks and withdraws a stale graph before scheduling again.
        reason = "Discovering inputs"
        try:
            current = Project.scan(self.root)
            if self.job is None:
                self.project = current
                self.attempts += 1
                self.job = self.pool.submit(discover, self.query, current)
            elif self.project is None or self.project.tree != current.tree:
                raise ValueError("Membership changed")
            elif self.job.done():
                if (error := self.job.exception()) is not None:
                    if current.stamps != self.project.stamps:
                        raise ValueError("Retry after edit")
                    reason = str(error)
                else:
                    capture = self.job.result()
                    for name, raw in capture.sources.items():
                        if self.project.read(name, len(raw)) != raw:
                            raise ValueError("Content changed")
                    if "error" not in capture.report["result"]:
                        return MANIFEST, capture.sources
                    reason = capture.report["result"]["error"]
        except Exception:
            self.project = None
            if self.job is not None and (self.job.cancel() or self.job.done()):
                self.job = None
            raise
        raise ValueError(reason)
