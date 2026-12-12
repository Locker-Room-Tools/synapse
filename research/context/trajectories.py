"""Measure compact request and response text for paired cross-call navigation."""

import argparse
import json
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from importlib import import_module
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch

from research.context.aliases import Aliases
from research.context.cost import handle_set_digest, wire
from research.context.replay import Payload
from research.inspect_replay import mixed_targets
from synapse.core.index import ReadProjections, SymbolIndex, symbol_handle
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_path

_HINT = (
    "Copy the session and 1-8 integer handles from responses into inspect. "
    "Never mix sessions. On alias rejection, repeat orientation."
)


class Snapshot(SymbolIndex):
    """Share one read-only transaction between the codec and both core renders."""

    def __init__(self, database: Path, reads: ReadProjections) -> None:
        self.db_path = database
        self.reads = reads

    @contextmanager
    def read_session(self) -> Iterator[ReadProjections]:
        yield self.reads


@contextmanager
def snapshot(database: Path) -> Iterator[Snapshot]:
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        yield Snapshot(database, ReadProjections(connection))


def measure_build(database: Path) -> Payload:
    times = []
    with snapshot(database) as index:
        for _ in range(31):
            start = perf_counter_ns()
            handles = []
            for handle, identity in index.reads.connection.execute("SELECT handle,id FROM symbols"):
                if symbol_handle(identity) != handle:
                    raise ValueError("Invalid persisted handle")
                handles.append(handle)
            ordered = tuple(sorted(handles))
            reverse = {h: i for i, h in enumerate(ordered)}
            digest = handle_set_digest(ordered)
            times.append(perf_counter_ns() - start)
    if len(reverse) != len(ordered):
        raise ValueError("Duplicate handle")
    return {"size": len(reverse), "digest": digest, "median_us": median(times) / 1000}


def follow(payload: Payload) -> tuple[str, int] | None:
    symbol = payload["symbols"][0]
    for key in ("callees", "callers"):
        for i, row in enumerate(symbol.get(key, [])):
            if row[0] is not None and row[0] != symbol["h"]:
                return key, i
    return None


def replay(root: Path, count: Callable[[str], int]) -> Payload:
    database = db_path(root)
    targets = mixed_targets(database)
    if len(targets) != 232:
        raise ValueError("Expected 232 pinned production symbols")
    with patch("secrets.token_urlsafe", return_value="V81_UF18epHZyW1slj7rpg"):
        aliases = Aliases(root)
    costs: dict[str, Counter[str]] = {step: Counter() for step in ("orient", "inspect", "follow")}
    encoding: list[int] = []
    decoding: list[int] = []
    bound: Counter[str] = Counter()
    previous_fallback = False

    def step(name: str, original: Payload, candidate: Payload) -> tuple[Payload, Payload]:
        nonlocal previous_fallback
        with snapshot(database) as index:
            if name == "orient":
                raw = orient_workspace(
                    index, OrientRequest(tuple(original["terms"])), workspace_root=root
                )
            else:
                start = perf_counter_ns()
                resolved = aliases.decode(
                    root, index.reads, candidate["session"], candidate["symbols"]
                )
                decoding.append(perf_counter_ns() - start)
                if resolved != tuple(original["symbols"]):
                    raise ValueError("Numeric selector changed identity")
                raw = inspect_symbols(index, InspectRequest(resolved), workspace_root=root)
                expected = inspect_symbols(
                    index, InspectRequest(tuple(original["symbols"])), workspace_root=root
                )
                if raw != expected or json.loads(raw)["symbols"][0]["h"] != resolved[0]:
                    raise ValueError("Inspection mismatch")
            baseline = json.loads(raw)
            start = perf_counter_ns()
            numeric = aliases.encode(root, index.reads, baseline)
            encoding.append(perf_counter_ns() - start)
            response = wire(numeric)
            received = json.loads(response)
            if wire(aliases.restore(root, index.reads, received)) != raw:
                raise ValueError("Response failed byte-exact round trip")
            # A full-handle fallback also changes the following request.
            request = original
            if name != "orient" and not previous_fallback:
                selectors = [aliases.bind(alias) for alias in candidate["symbols"]]
                request = {"symbols": selectors}
                if [aliases.unbind(value) for value in selectors] != candidate["symbols"]:
                    raise ValueError("Bound request changed alias")
            encoded = wire(aliases.bind_payload(received))
            restored = aliases.unbind_payload(json.loads(encoded))
            if restored != received:
                raise ValueError("Bound response changed alias")
            previous_fallback = len(encoded) > 4 * baseline["budget"]["budget_tokens"]
            bound.update(
                calls=1,
                input=count(wire(request)),
                output=count(raw if previous_fallback else encoded),
                fallback=int(previous_fallback),
            )
        costs[name].update(
            calls=1,
            full_in=count(wire(original)),
            full_out=count(raw),
            numeric_in=count(wire(candidate)),
            numeric_out=count(response),
            overflow=int(len(response) > 4 * baseline["budget"]["budget_tokens"]),
        )
        return baseline, received

    retry_tokens = 0
    for handle, term in targets:
        request = {"terms": [term]}
        base, numeric = step("orient", request, request)
        found = next(
            (
                numeric[key][i]["h"]
                for key in ("matches", "weak")
                for i, item in enumerate(base.get(key, []))
                if item["h"] == handle
            ),
            None,
        )
        if found is None:
            continue
        selector = {"session": numeric["session"], "symbols": [found]}
        retry_tokens += sum(
            count(wire(message))
            for message in (
                selector,
                {"error": "alias_rejected"},
                request,
                numeric,
            )
        )
        base, numeric = step("inspect", {"symbols": [handle]}, selector)
        selected = follow(base)
        if selected is not None:
            key, pos = selected
            step(
                "follow",
                {"symbols": [base["symbols"][0][key][pos][0]]},
                {"session": numeric["session"], "symbols": [numeric["symbols"][0][key][pos][0]]},
            )
    return {
        "steps": costs,
        "total": sum(costs.values(), Counter()),
        "bound": bound,
        "instruction_tokens": count(_HINT),
        "modelled_first_inspect_retry_tokens": retry_tokens,
        "encode_median_us": median(encoding) / 1000,
        "decode_median_us": median(decoding) / 1000,
        "full_build": measure_build(database),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    encoding = import_module("tiktoken").get_encoding("o200k_base")
    print(
        json.dumps(
            replay(
                parser.parse_args().root.resolve(), lambda text: len(encoding.encode_ordinary(text))
            ),
            indent=2,
        )
    )
