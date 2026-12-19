"""Import rust-analyzer SCIP protobuf JSON outside the navigation request path."""

import json
from collections import defaultdict
from collections.abc import Mapping

from synapse.core.index import hash_source
from synapse.core.semantics.evidence import BatchManifest, Evidence, Location


def rust_location(
    file: str, raw: bytes, coords: list[int], *, starts: list[int] | None = None
) -> Location:
    """Convert a SCIP or negotiated UTF-8 LSP range to the same byte interval."""
    if starts is None:
        starts = [0, *(i + 1 for i, c in enumerate(raw) if c == 10)]
    if (
        not isinstance(coords, list)
        or len(coords) not in (3, 4)
        or any(type(n) is not int or n < 0 for n in coords)
    ):
        raise ValueError("Invalid SCIP range")

    def offset(line: int, column: int) -> int:
        if line >= len(starts):
            raise ValueError("Invalid SCIP line")
        pos = starts[line] + column
        limit = starts[line + 1] - 1 if line + 1 < len(starts) else len(raw)
        if pos > limit or (pos < len(raw) and raw[pos] & 0xC0 == 0x80):
            raise ValueError("Invalid SCIP UTF-8 column")
        return pos

    start = offset(coords[0], coords[1])
    end = offset(coords[0] if len(coords) == 3 else coords[2], coords[-1])
    if end < start:
        raise ValueError("Reversed SCIP range")
    return Location(file, start, end, tuple(coords))


def load_rust_scip(
    payload: bytes, manifest: BatchManifest, *, sources: Mapping[str, bytes]
) -> dict[tuple[str, int], tuple[Evidence, ...]]:
    """Read one producer-stamped export. Keys are (file, UTF-8 use offset)."""
    snapshot = manifest.snapshot
    if hash_source(payload) != manifest.digest:
        raise ValueError("SCIP artifact digest mismatch")
    try:
        index = json.loads(payload)
        meta = index["metadata"]
        tool = meta["toolInfo"]
        if (
            snapshot.provider != "rust-analyzer"
            or tool["name"] != snapshot.provider
            or tool["version"] != snapshot.version
            or meta["projectRoot"] != snapshot.root.as_uri()
            or meta["textDocumentEncoding"] != "UTF8"
        ):
            raise ValueError("SCIP provider or project mismatch")
        if (
            tuple(sorted((path, hash_source(data)) for path, data in sources.items()))
            != snapshot.hashes
        ):
            raise ValueError("SCIP input snapshot mismatch")
        if not isinstance(index["documents"], list):
            raise ValueError("Invalid SCIP document list")
        definitions: dict[tuple[str, str], list[Location]] = defaultdict(list)
        uses: dict[tuple[str, int], list[tuple[Location, tuple[str, str]]]] = defaultdict(list)
        seen: set[str] = set()
        for doc in index["documents"]:
            file = doc["relativePath"]
            if file in seen or file not in sources or doc["language"] != "rust":
                raise ValueError("Unexpected SCIP document")
            if doc["positionEncoding"] != "UTF8CodeUnitOffsetFromLineStart":
                raise ValueError("Unsupported SCIP coordinate encoding")
            seen.add(file)
            raw = sources[file]
            raw.decode("utf-8")
            starts = [0, *(i + 1 for i, c in enumerate(raw) if c == 10)]
            for occurrence in doc.get("occurrences", []):
                symbol = occurrence["symbol"]
                roles = occurrence.get("symbolRoles", 0)
                if not isinstance(symbol, str) or not symbol or type(roles) is not int or roles < 0:
                    raise ValueError("Invalid SCIP occurrence")
                identity = (file if symbol.startswith("local ") else "", symbol)
                loc = rust_location(file, raw, occurrence["range"], starts=starts)
                if loc.start == loc.end == 0 and roles & 1:
                    continue  # Synthetic per-document module marker.
                if loc.start == loc.end:
                    raise ValueError("Empty SCIP range")
                if roles & 1:
                    definitions[identity].append(loc)
                else:
                    uses[file, loc.start].append((loc, identity))
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("Invalid SCIP document") from error
    targets = {key: tuple(rows) for key, rows in definitions.items()}
    return {
        pos: tuple(
            Evidence(snapshot, loc, "reference", key[1], targets.get(key, ())) for loc, key in rows
        )
        for pos, rows in uses.items()
    }
