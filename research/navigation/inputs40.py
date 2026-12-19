"""Bounded membership and input checks for the trusted cycle 39 fixtures."""

import os
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

type Tree = dict[str, bool]  # root-relative path -> is directory
MANIFEST = "tsconfig.json"
LIMIT = 2048


def inventory(
    root: Path,
    *,
    scan: Callable[[Path], AbstractContextManager[Iterator[os.DirEntry[str]]]] = os.scandir,
) -> Tree:
    names: Tree = {}
    pending = [root]
    manifests = set()
    dependency = False
    while pending:
        parent = pending.pop()
        with scan(parent) as entries:
            for entry in entries:
                if len(names) >= LIMIT:
                    raise ValueError("Entry limit")
                name = entry.name
                path = parent / name
                relative = path.relative_to(root)
                directory = entry.is_dir(follow_symlinks=False)
                names[relative.as_posix()] = directory
                if directory:
                    if name != ".git":
                        pending.append(path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    raise ValueError("Linked or special input")
                if parent == root and (
                    name in {MANIFEST, "go.mod", "Cargo.toml", "pyrightconfig.json"}
                    or path.suffix == ".csproj"
                ):
                    manifests.add(name)
                if name == MANIFEST and parent != root:
                    raise ValueError("Nested project")
                if "node_modules" in relative.parts[:-1]:
                    dependency = True
                elif name == "jsconfig.json" or name.endswith(
                    (".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
                ):
                    raise ValueError("Unsupported source")
    if manifests != {MANIFEST}:
        raise ValueError("Missing or ambiguous manifest")
    if dependency and names.get("package.json") is not False:
        raise ValueError("Missing root package boundary")
    return names


def selected(tree: Tree, trace: list[list[Any]]) -> dict[str, bytes]:
    """Check compiler answers against the pre-discovery inventory, including absences."""
    raw: dict[str, bytes] = {}
    for op, name, value in trace:
        if op == "read" and value is not None:
            raw[name] = value.encode()
            op, value = "file", True
        if op in ("file", "read"):
            valid = (tree.get(name) is False) == bool(value)
        elif op == "dir":
            valid = (not name or tree.get(name) is True) == value
        elif op == "list":
            listing: dict[str, list[str]] = {"files": [], "directories": []}
            for path, directory in sorted(tree.items()):
                parent, _, child = path.rpartition("/")
                if parent == name:
                    listing["directories" if directory else "files"].append(child)
            valid = listing == value
        else:
            raise ValueError("Unknown observation")
        if not valid:
            raise ValueError("Inconsistent discovery")
    if MANIFEST not in raw or sum(map(len, raw.values())) > 8 * 1024 * 1024:
        raise ValueError("Invalid capture")
    return raw


@dataclass(slots=True)
class Inputs:
    root: Path
    pool: ThreadPoolExecutor
    discover: Callable[[Tree], dict[str, bytes]]
    tree: Tree | None = None
    job: Future[dict[str, bytes]] | None = None

    def __call__(self) -> tuple[str, dict[str, bytes]]:
        # SemanticWorkspace serializes checks. A stale read withdraws first.
        # Only the monitor checks again when there is no published result.
        try:
            current = inventory(self.root)
            if self.job is None:
                self.tree = current
                self.job = self.pool.submit(self.discover, current)
            elif current != self.tree:
                raise ValueError("Membership changed")
            elif self.job.done():
                raw = self.job.result()
                for name, expected in raw.items():
                    with (self.root / name).open("rb") as stream:
                        if stream.read(len(expected) + 1) != expected:
                            raise ValueError("Content changed")
                return MANIFEST, raw
        except Exception:
            self.tree = None
            if self.job is not None and (self.job.cancel() or self.job.done()):
                self.job = None
            raise
        raise ValueError("Discovering inputs")
