"""Compiler-selected calls in an explicitly loaded local Go module."""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from synapse.core.index import hash_source
from synapse.core.semantics.evidence import Evidence, Location, Snapshot
from synapse.core.semantics.process import run_helper


@dataclass(frozen=True, slots=True)
class GoProducer:
    """Supply the local go/packages helper and its evaluated build description."""

    helper: Path
    describe: bool = False
    sdk: Path | None = None

    def __call__(
        self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> dict[tuple[str, int], tuple[Evidence, ...]]:
        return self.export(snapshot, sources, cancel)[0]

    def export(
        self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> tuple[dict[tuple[str, int], tuple[Evidence, ...]], frozenset[str]]:
        """Return validated sites and every file in the same compiler selection."""
        if cancel.is_set():
            return {}, frozenset()
        if not self.helper.is_absolute():
            raise ValueError("Go requires an absolute helper path")
        build = json.loads(snapshot.build)
        if (
            snapshot.provider != "go/packages"
            or not isinstance(build, dict)
            or build.get("Compiler") != snapshot.version
            or "go.mod" not in sources
        ):
            raise ValueError("Incomplete Go build")
        if tuple(sorted((f, hash_source(raw)) for f, raw in sources.items())) != snapshot.hashes:
            raise ValueError("Stale Go inputs")
        env = dict(os.environ, GOROOT=str(self.sdk)) if self.sdk is not None else None
        if self.describe:
            query = json.dumps(dict(Root=str(snapshot.root), Build=build)).encode()
            raw = run_helper("Go", [self.helper], query, cancel, "--describe", env=env)
            if raw is None or cancel.is_set():
                return {}, frozenset()
            description = json.loads(raw)
            if not isinstance(description, dict) or any(
                description.get(k) != v for k, v in build.items()
            ):
                raise ValueError("Go build selection changed")
            build = description
        if not isinstance(build.get("Packages"), dict) or not build["Packages"]:
            raise ValueError("Incomplete Go build")
        active: set[str] = set()
        for package in build["Packages"].values():
            files = package.get("Files") if isinstance(package, dict) else None
            if not isinstance(files, list) or not files:
                raise ValueError("Missing Go package files")
            for name in files:
                if (
                    not isinstance(name, str)
                    or name not in sources
                    or not name.endswith(".go")
                    or (snapshot.root / name).resolve().relative_to(snapshot.root).as_posix()
                    != name
                ):
                    raise ValueError("Invalid Go package input")
                active.add(name)

        request = json.dumps(
            dict(Root=str(snapshot.root), Build=build, Hashes=dict(snapshot.hashes))
        ).encode()
        response = run_helper("Go", [self.helper], request, cancel, env=env)
        if response is None:
            return {}, frozenset()
        result = json.loads(response)
        if (
            not isinstance(result, dict)
            or "Gap" in result
            or result.get("Build") != build
            or not isinstance(result.get("Facts"), list)
            or not isinstance(result.get("External", []), list)
        ):
            raise ValueError("Incomplete or changed Go package")

        def location(row: object) -> Location:
            if not isinstance(row, dict):
                raise ValueError("Invalid Go location")
            file, start, end = row.get("File"), row.get("Start"), row.get("End")
            if (
                not isinstance(file, str)
                or file not in active
                or type(start) is not int
                or type(end) is not int
                or not 0 <= start < end <= len(sources[file])
            ):
                raise ValueError("Invalid Go range")
            sources[file][start:end].decode()
            return Location(file, start, end, (start, end))

        batch: dict[tuple[str, int], tuple[Evidence, ...]] = {}
        for value in result.get("External", []):
            site = location(value)
            key = (site.file, site.start)
            if key in batch:
                raise ValueError("Duplicate external Go site")
            batch[key] = ()
        for row in result["Facts"]:
            if (
                not isinstance(row, dict)
                or not isinstance(row.get("Symbol"), str)
                or not row["Symbol"]
            ):
                raise ValueError("Invalid Go fact")
            site = location(row.get("Site"))
            target = location(row.get("Target"))
            owner = location(row["Owner"]) if row.get("Owner") is not None else None
            role = row.get("Role")
            key = (site.file, site.start)
            if (
                key in batch
                or role not in ("declaration", "call")
                or (role == "call") != (owner is not None)
                or (owner and owner.file != site.file)
                or sources[site.file][site.start : site.end]
                != sources[target.file][target.start : target.end]
            ):
                raise ValueError("Mismatched Go site")
            batch[key] = (Evidence(snapshot, site, role, row["Symbol"], (target,), owner),)
        return batch, frozenset(active)
