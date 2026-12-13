"""Replay explicit known projections on local trial logs or a pinned Synapse index."""

import argparse
import json
from base64 import urlsafe_b64encode
from collections import Counter
from collections.abc import Callable, Iterator
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from typing import Any

from research.benchmarks.trial import wire
from research.context.trajectories import follow
from research.inspect_replay import mixed_targets
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_path

type Data = dict[str, Any]
type Session = list[tuple[Data, str]]
GUIDE = (
    "For {reuse:N}, read the last inspection containing symbols. "
    "Zero means coverage.extraction, positive N means symbol N's siblings (one-based). "
    "If unavailable, retry without known."
)


def slots(data: Data) -> Iterator[tuple[str, Data, str, str]]:
    if "symbols" in data:
        if "extraction" in data["coverage"]:
            yield "0", data["coverage"], "extraction", ""
        for i, symbol in enumerate(data["symbols"], 1):
            if "siblings" in symbol:
                yield str(i), symbol, "siblings", data["files"][symbol["f"]]


def stamp(key: str, path: str, value: object) -> str:
    digest = sha256(wire([key, path, value]).encode()).digest()
    return urlsafe_b64encode(digest[:16]).decode().rstrip("=")


def selectors(previous: Data) -> dict[str, str]:
    return {i: stamp(key, path, obj[key]) for i, obj, key, path in slots(previous)}


def project(raw: str, known: dict[str, str]) -> str:
    data = json.loads(raw)
    by_stamp = {v: k for k, v in known.items()}
    for _, obj, key, path in slots(data):
        slot = by_stamp.get(stamp(key, path, obj[key]))
        if slot is not None:
            obj[key] = {"reuse": int(slot)}
    reply = wire(data)
    return reply if len(reply) < len(raw) else raw


def restore(reply: str, known: dict[str, str], previous: Data) -> str | None:
    data = json.loads(reply)
    cached = {i: obj[key] for i, obj, key, _ in slots(previous)}
    for _, obj, key, path in slots(data):
        if isinstance(obj[key], dict):
            slot = str(obj[key]["reuse"])
            if slot not in cached or known.get(slot) != stamp(key, path, cached[slot]):
                return None
            obj[key] = cached[slot]
    return wire(data)


def measure(session: Session, count: Callable[[str], int]) -> Counter[str]:
    totals = Counter(sessions=1, guide=count(GUIDE))
    previous: Data = {}
    for args, raw in session:
        known = {}
        if "symbols" in args and "line" not in args and args.get("mode", "default") == "default":
            known = selectors(previous)
        reply = project(raw, known) if known else raw
        request = wire({**args, "known": known} if known else args)
        original, output = count(wire(args)), count(raw)
        sent = count(request)
        full = original + output
        totals.update(
            calls=1,
            full=full,
            replies=output,
            selectors=sent - original,
            candidate=sent + count(reply),
        )
        assert restore(reply, known, previous) == raw
        if reply != raw:
            assert restore(reply, known, {}) is None
            assert restore(project(raw, {}), {}, {}) == raw
            if not totals["retry"]:
                totals.update(retry=full, retry_arguments=original, recovered=1)
            totals.update(hits=1)
        data = json.loads(raw)
        if "symbols" in data:
            previous = data
    totals["candidate"] += totals["guide"]
    totals["wins"] = int(totals["candidate"] < totals["full"])
    return totals


def pinned(root: Path) -> Iterator[Session]:
    index = SymbolIndex(db_path(root))
    for handle, term in mixed_targets(index.db_path):
        raw = orient_workspace(index, OrientRequest((term,)), workspace_root=root)
        session: Session = [({"terms": [term]}, raw)]
        data = json.loads(raw)
        if any(m["h"] == handle for k in ("matches", "weak") for m in data.get(k, [])):
            for _ in range(2):
                raw = inspect_symbols(index, InspectRequest((handle,)), workspace_root=root)
                session.append(({"symbols": [handle]}, raw))
                data = json.loads(raw)
                if selected := follow(data):
                    key, pos = selected
                    handle = data["symbols"][0][key][pos][0]
                else:
                    break
        yield session


def complete(logs: list[Path]) -> Iterator[Session]:
    for log in logs:
        rows = [json.loads(row) for row in log.read_text(encoding="utf-8").splitlines()]
        if rows and rows[-1]["tool"] == "answer":
            assert rows[0]["tool"] == "orient"
            yield [(row["args"], row["output"]) for row in rows[:-1]]


def check() -> None:
    previous: Data = {
        "files": ["a.py"],
        "symbols": [{"f": 0, "siblings": [{"n": "old", "l": 1}], "src": "A"}],
        "coverage": {},
    }
    known = selectors(previous)
    raw = wire(previous)
    reply = project(raw, known)
    assert reply != raw and restore(reply, known, previous) == raw
    assert restore(reply, known, {}) is None
    for changed in (raw.replace("old", "new"), raw.replace("a.py", "b.py")):
        assert project(changed, known) == changed
    assert restore(reply, known, json.loads(raw.replace("old", "new"))) is None
    changed = raw.replace('"A"', '"B"')
    assert restore(project(changed, known), known, previous) == changed
    previous["coverage"]["extraction"] = [{"language": "python"}]
    changed = wire(previous).replace("python", "typescript")
    reply = project(changed, selectors(previous))
    assert "typescript" in reply and restore(reply, selectors(previous), previous) == changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path)
    parser.add_argument("logs", nargs="*", type=Path)
    args = parser.parse_args()
    check()
    codec = import_module("tiktoken").get_encoding("o200k_base")
    sessions = pinned(args.index.resolve()) if args.index else complete(args.logs)
    totals: Counter[str] = Counter()
    for session in sessions:
        totals.update(measure(session, lambda text: len(codec.encode_ordinary(text))))
    if not totals:
        parser.error("Provide complete trial logs or --index ROOT")
    print(wire(totals))


if __name__ == "__main__":
    main()
