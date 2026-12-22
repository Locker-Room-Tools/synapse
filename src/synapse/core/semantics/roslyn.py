"""Roslyn point queries and verified calls on a caller-supplied C# compilation."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from synapse.core.semantics.evidence import Evidence, Snapshot, utf16_location
from synapse.core.semantics.process import run_helper

type Batch = dict[tuple[str, int], tuple[Evidence, ...]]


class UnsupportedInputs(ValueError):
    """The provider cannot track every required build input."""


@dataclass(frozen=True, slots=True)
class RoslynPoint:
    """One invocation name at a UTF-8 byte offset, for an explicit SemanticWorkspace."""

    dotnet: Path
    helper: Path
    file: str
    offset: int
    project: str | None = None

    def __call__(self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        return _query(self, snapshot, sources, cancel)[0]


@dataclass(frozen=True, slots=True)
class RoslynCalls:
    """Collect ordinary invocation sites across one explicitly selected project graph."""

    protocol = "synapse-roslyn/2"
    dotnet: Path
    helper: Path
    project: str
    describe: bool = False

    def __call__(self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event) -> Batch:
        return self.export(snapshot, sources, cancel)[0]

    def export(
        self, snapshot: Snapshot, sources: Mapping[str, bytes], cancel: Event
    ) -> tuple[Batch, frozenset[str] | None]:
        """Keep document membership unknown for helpers reporting only build inputs."""
        return _query(self, snapshot, sources, cancel)


def _check_gap(reply: object) -> None:
    if isinstance(reply, dict) and reply.get("gap") == "unsupported-inputs":
        raise UnsupportedInputs("Untracked project inputs")


def _query(
    query: RoslynPoint | RoslynCalls,
    snapshot: Snapshot,
    sources: Mapping[str, bytes],
    cancel: Event,
) -> tuple[Batch, frozenset[str] | None]:
    if cancel.is_set():
        return {}, None
    if snapshot.provider != "Roslyn" or (
        query.project is None and snapshot.build != "net11.0/corelib"
    ):
        raise ValueError("Unsupported Roslyn compilation")
    if not query.dotnet.is_absolute() or not query.helper.is_absolute():
        raise ValueError("Roslyn requires absolute tool paths")
    if not query.helper.is_file():
        raise FileNotFoundError(query.helper)
    if (
        Snapshot.capture(
            snapshot.root,
            sources,
            provider=snapshot.provider,
            version=snapshot.version,
            build=snapshot.build,
            generation=snapshot.generation,
        )
        != snapshot
    ):
        raise ValueError("Stale Roslyn inputs")
    documents: frozenset[str] | None = None
    selected: set[str] | frozenset[str] = set(sources)
    build = None
    request: dict[str, object] = {}
    if query.project is not None:
        build = json.loads(snapshot.build)
        path = (snapshot.root / query.project).resolve()
        if (
            not isinstance(build, dict)
            or build.get("project") != query.project
            or not all(
                isinstance(build.get(k), str) and build[k] for k in ("framework", "configuration")
            )
            or query.project not in sources
            or not query.project.endswith(".csproj")
            or path.relative_to(snapshot.root).as_posix() != query.project
        ):
            raise ValueError("Invalid Roslyn project")
        request.update(root=str(snapshot.root), build=build)
        if isinstance(query, RoslynCalls) and query.describe:
            # Directory membership is local snapshot identity, outside the helper protocol.
            build.pop("directory_digest", None)
            request["managed"] = True
            raw = run_helper(
                "Roslyn",
                [query.dotnet, query.helper],
                json.dumps(request).encode(),
                cancel,
                "--describe",
            )
            if raw is None or cancel.is_set():
                return {}, None
            description = json.loads(raw)
            _check_gap(description)
            if (
                not isinstance(description, dict)
                or description.get("protocol") != query.protocol
                or "gap" in description
                or any(description.get(k) != v for k, v in build.items())
            ):
                raise ValueError("Incomplete or changed Roslyn project")
            build = description
            request["build"] = build
        files = build.get("files")
        if (
            not isinstance(files, list)
            or not all(isinstance(f, str) and f in sources for f in files)
            or query.project not in files
            or (isinstance(query, RoslynPoint) and query.file not in files)
        ):
            raise ValueError("Invalid Roslyn project")
        selected = set(files)
        if (
            isinstance(query, RoslynCalls)
            and not query.describe
            and any(name.endswith(".cs") and name not in selected for name in sources)
        ):
            raise ValueError("Invalid Roslyn project inputs")
        if "documents" in build:
            paths = build["documents"]
            if not isinstance(paths, list) or not all(
                isinstance(f, str) and f.endswith(".cs") and f in selected for f in paths
            ):
                raise ValueError("Invalid Roslyn documents")
            documents = frozenset(paths)
            selected = documents
        request["hashes"] = dict(snapshot.hashes)
    texts = {
        name: data.decode()
        for name, data in sources.items()
        if name.endswith(".cs") and name in selected
    }
    if query.project is None:
        request["sources"] = texts
    if isinstance(query, RoslynPoint):
        if query.file not in texts or not 0 <= query.offset < len(sources[query.file]):
            raise ValueError("Invalid Roslyn point")
        prefix = sources[query.file][: query.offset].decode(
            "utf-8-sig" if query.project else "utf-8"
        )
        position = len(prefix.encode("utf-16-le")) // 2
        request.update(file=query.file, position=position)
    args = ("--calls",) if isinstance(query, RoslynCalls) else ()
    response = run_helper(
        "Roslyn", [query.dotnet, query.helper], json.dumps(request).encode(), cancel, *args
    )
    if response is None:
        return {}, None
    result = json.loads(response)
    _check_gap(result)
    if not isinstance(result, dict):
        raise ValueError("Mismatched Roslyn response")
    if query.project is not None and ("gap" in result or result.get("build") != build):
        raise ValueError("Incomplete or changed Roslyn project")
    if result.get("provider") != snapshot.version:
        raise ValueError("Mismatched Roslyn response")
    if isinstance(query, RoslynCalls):
        return _calls(snapshot, sources, texts, result.get("calls")), documents
    return _points(query, snapshot, texts, request["position"], result), None


def _points(
    query: RoslynPoint,
    snapshot: Snapshot,
    texts: Mapping[str, str],
    position: object,
    result: dict[str, object],
) -> dict[tuple[str, int], tuple[Evidence, ...]]:
    rows = result.get("facts")
    if (
        result.get("file") != query.file
        or type(result.get("position")) is not int
        or result["position"] != position
        or not isinstance(rows, list)
    ):
        raise ValueError("Mismatched Roslyn response")
    grouped: dict[tuple[str, int], list[Evidence]] = {(query.file, query.offset): []}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid Roslyn fact")
        role, symbol, targets = row.get("role"), row.get("display"), row.get("targets")
        if (
            role not in ("type", "declaration", "candidate", "alternative")
            or not isinstance(symbol, str)
            or not symbol
            or not isinstance(targets, list)
        ):
            raise ValueError("Invalid Roslyn fact")
        site = utf16_location(row.get("site"), texts, query.project is not None)
        if site.file != query.file or (
            site.end > query.offset if role == "type" else site.start != query.offset
        ):
            raise ValueError("Wrong Roslyn site")
        fact = Evidence(
            snapshot,
            site,
            role,
            symbol,
            tuple(utf16_location(t, texts, query.project is not None) for t in targets),
        )
        grouped.setdefault((site.file, site.start), []).append(fact)
    return {key: tuple(facts) for key, facts in grouped.items()}


def _calls(
    snapshot: Snapshot, sources: Mapping[str, bytes], texts: Mapping[str, str], rows: object
) -> dict[tuple[str, int], tuple[Evidence, ...]]:
    if not isinstance(rows, list):
        raise ValueError("Missing Roslyn calls")
    batch: dict[tuple[str, int], tuple[Evidence, ...]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid Roslyn call")
        site = utf16_location(row.get("site"), texts, True)
        key = site.file, site.start
        if key in batch:
            raise ValueError("Duplicate Roslyn site")
        role = row.get("role")
        if role == "unavailable":
            batch[key] = ()
            continue
        owner = utf16_location(row.get("owner"), texts, True)
        target = utf16_location(row.get("target"), texts, True)
        body = None
        if row.get("sharedBody") is not None:
            body = utf16_location(row["sharedBody"], texts, True)
            if (
                role != "call"
                or body.file != site.file
                or not owner.end <= body.start < site.start < site.end < body.end
            ):
                raise ValueError("Invalid Roslyn shared body")
        symbol = row.get("display")
        if (
            role not in ("call", "declaration")
            or not isinstance(symbol, str)
            or not symbol
            or owner.file != site.file
            or owner.end > site.start
            or sources[site.file][site.start : site.end]
            != sources[target.file][target.start : target.end]
        ):
            raise ValueError("Mismatched Roslyn call")
        batch[key] = (Evidence(snapshot, site, role, symbol, (target,), owner, body),)
    return batch
