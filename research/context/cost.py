"""Measure inspection handle encodings and character estimates on the pinned corpus."""

import argparse
import json
from base64 import urlsafe_b64encode
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from hashlib import blake2b
from importlib import import_module
from pathlib import Path
from typing import Any

from research.context.replay import Payload, inspect_arm
from research.inspect_replay import mixed_targets
from synapse.core.index import SymbolIndex
from synapse.core.workspace import db_path

_GROUPS = ("callers", "callees", "refs_in", "refs_out")
_SOURCE_FLAGS = (
    "source_truncated",
    "source_shortened",
    "source_omitted",
    "source_stale",
    "source_unavailable",
)
_BUDGET = 2400


def wire(payload: Payload) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def map_handles(payload: Payload, replace: Callable[[Any], Any]) -> Payload:
    def declaration(entry: Payload) -> Payload:
        result = {**entry, "h": replace(entry["h"])}
        if "parent" in entry:
            result["parent"] = declaration(entry["parent"])
        for key in ("children", "siblings", "class_peers"):
            if key in entry:
                result[key] = [declaration(child) for child in entry[key]]
        for key in _GROUPS:
            if key in entry:
                result[key] = [
                    [replace(row[0]), *row[1:]] if row[0] is not None else row for row in entry[key]
                ]
        return result

    result = payload.copy()
    for key in ("symbols", "continuations"):
        if key in payload:
            result[key] = [declaration(entry) for entry in payload[key]]
    if "coverage" in payload:
        coverage = payload["coverage"]
        result["coverage"] = {
            key: [replace(handle) for handle in value] if key in _SOURCE_FLAGS else value
            for key, value in coverage.items()
        }
    return result


def handle_set_digest(handles: tuple[str, ...]) -> str:
    encoded = "\n".join(handles).encode()
    return urlsafe_b64encode(blake2b(encoded, digest_size=16).digest()).decode().rstrip("=")


def sorted_handles(handles: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(set(handles)))


def encode_local(payload: Payload) -> Payload:
    ids: dict[str, int] = {}
    encoded = map_handles(payload, lambda handle: ids.setdefault(handle, len(ids)))
    return {**encoded, "handles_by_index": list(ids)}


def decode_local(payload: Payload) -> Payload:
    body = payload.copy()
    handles = body.pop("handles_by_index")
    return map_handles(body, lambda index: resolve_alias(handles, index))


def resolve_alias(handles: Sequence[str], index: object) -> str:
    if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(handles):
        raise ValueError(f"Invalid handle alias: {index!r}")
    return handles[index]


def encode_tagged(payload: Payload, ids: dict[str, int], digest: str) -> Payload:
    return {**map_handles(payload, ids.__getitem__), "sorted_handle_set_digest": digest}


def decode_tagged(payload: Payload, handles: Iterable[str]) -> Payload:
    return _decode_tagged(payload, sorted_handles(handles))


def _decode_tagged(payload: Payload, ordered: tuple[str, ...]) -> Payload:
    body = payload.copy()
    if body.pop("sorted_handle_set_digest") != handle_set_digest(ordered):
        raise ValueError("Handle set digest mismatch")
    return map_handles(body, lambda index: resolve_alias(ordered, index))


def prefix(handle: str) -> str:
    return handle[:13]


def replay(root: Path, count: Callable[[str], int]) -> Payload:
    database = db_path(root)
    targets = mixed_targets(database)
    if len(targets) != 232:
        raise ValueError(f"Expected 232 mixed-caller targets, got {len(targets)}")
    index = SymbolIndex(database)
    with index.read_session() as reads:
        handles = sorted_handles(
            row[0] for row in reads.connection.execute("SELECT handle FROM symbols")
        )
    ids = {handle: position for position, handle in enumerate(handles)}
    digest = handle_set_digest(handles)
    prefixes = {prefix(handle): handle for handle in handles}
    if len(prefixes) != len(handles):
        raise ValueError("11-character handle prefixes collide in the pinned corpus")

    samples: Payload = {}
    for size in (1, 3):
        tokens: Counter[str] = Counter()
        estimates: dict[int, Counter[str]] = {3: Counter(), 4: Counter()}
        requests = len(targets) // size
        for start in range(0, requests * size, size):
            keys = tuple(handle for handle, _ in targets[start : start + size])
            raw = inspect_arm(index, root, keys, "baseline").raw
            baseline = json.loads(raw)
            short = map_handles(baseline, prefix)
            local = encode_local(baseline)
            tagged = encode_tagged(baseline, ids, digest)
            for name, encoded, decoded in (
                ("prefix", short, map_handles(short, prefixes.__getitem__)),
                ("local", local, decode_local(local)),
                ("tagged", tagged, _decode_tagged(tagged, handles)),
            ):
                if wire(decoded) != raw:
                    raise ValueError(f"{name} did not round-trip the inspection")
                tokens[name] += count(wire(encoded))
            actual = count(raw)
            tokens["baseline"] += actual
            tokens["baseline_over_budget"] += int(actual > _BUDGET)
            for divisor, metrics in estimates.items():
                estimate = (len(raw) + divisor - 1) // divisor
                metrics["absolute_error"] += abs(estimate - actual)
                metrics["signed_error"] += estimate - actual
                metrics["flags_over_budget"] += int(estimate > _BUDGET)
                metrics["misses_over_budget"] += int(estimate <= _BUDGET < actual)
        samples[str(size)] = {
            "requests": requests,
            "tokens": tokens,
            "estimates": {
                str(divisor): {
                    "mean_absolute_error": metrics["absolute_error"] / requests,
                    "mean_signed_error": metrics["signed_error"] / requests,
                    "flags_over_budget": metrics["flags_over_budget"],
                    "misses_over_budget": metrics["misses_over_budget"],
                }
                for divisor, metrics in estimates.items()
            },
        }
    return {"handle_count": len(handles), "handle_set_digest": digest, "inspection": samples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    encoding = import_module("tiktoken").get_encoding("o200k_base")
    print(
        json.dumps(
            replay(args.workspace.resolve(), lambda raw: len(encoding.encode_ordinary(raw))),
            indent=2,
        )
    )
