"""Replay paired sibling selections against an existing, pinned corpus index."""

import argparse
import csv
import json
from collections import Counter
from collections.abc import Callable, Iterator
from importlib import import_module
from pathlib import Path
from typing import Any, NamedTuple
from unittest.mock import patch

from research.inspect_replay import expand_sites, mixed_targets
from synapse.core.index import ReadProjections, SymbolIndex
from synapse.core.models import Symbol, SymbolKind
from synapse.core.navigation import (
    InspectRequest,
    OrientRequest,
    inspect_symbols,
    inspection,
    orient_workspace,
)
from synapse.core.workspace import db_path

_GROUPS = ("callers", "callees", "refs_in", "refs_out")
_ARMS = ("baseline", "candidate")
_BUILD_SELECTED = inspection._build_selected
Payload = dict[str, Any]
SiteIdentity = tuple[object, ...]


def nearest_siblings(reads: ReadProjections, anchor: Symbol) -> list[Symbol]:
    ids = [
        row[0]
        for row in reads.connection.execute(
            """
            SELECT id FROM symbols
            WHERE file_id = (SELECT id FROM files WHERE path = ?)
              AND container_id IS NULL AND kind != ? AND id != ?
            ORDER BY abs(start_line - ?), start_line, id
            LIMIT 3
            """,
            (anchor.file_path, SymbolKind.IMPORT, anchor.id, anchor.start_line),
        )
    ]
    symbols = reads.get_symbols_by_ids(ids)
    return [symbols[id_] for id_ in ids]


def _build_candidate(
    reads: ReadProjections, request_keys: tuple[str, ...], workspace_root: Path
) -> inspection._Evidence:
    evidence = _BUILD_SELECTED(reads, request_keys, workspace_root)
    for item in evidence.selected:
        item.siblings = nearest_siblings(reads, item.symbol)
    return evidence


def paired_inspect(index: SymbolIndex, root: Path, handles: tuple[str, ...]) -> tuple[str, str]:
    request = InspectRequest(symbols=handles)
    baseline = inspect_symbols(index, request, workspace_root=root)
    with patch.object(inspection, "_build_selected", _build_candidate):
        candidate = inspect_symbols(index, request, workspace_root=root)
    return baseline, candidate


def relation_sites(payload: Payload) -> Counter[SiteIdentity]:
    files = payload.get("files", [])

    def location(entry: Payload) -> tuple[str | None, int | None]:
        path = files[entry["f"]] if "f" in entry else None
        return path, entry.get("l")

    def sites(rows: list[Payload], prefix: SiteIdentity) -> Iterator[SiteIdentity]:
        for site in rows:
            yield (*prefix, *location(site), site.get("res"), site.get("conf"), site.get("use"))

    result: Counter[SiteIdentity] = Counter()
    for symbol in payload.get("symbols", []):
        for direction in _GROUPS:
            for group in symbol.get(direction, []):
                endpoint = (group.get("h"), group.get("n"), *location(group))
                result.update(sites(group["sites"], (symbol["h"], direction, *endpoint)))
        result.update(sites(symbol.get("hypotheses", []), (symbol["h"], "hypotheses")))
    return result


def compare_evidence(baseline: Payload, candidate: Payload, batch: tuple[str, ...]) -> int:
    old_sites = relation_sites(baseline)
    new_sites = relation_sites(candidate)
    if lost := old_sites - new_sites:
        raise ValueError(f"{batch}: candidate lost relation sites: {lost}")
    by_handle = {symbol["h"]: symbol for symbol in candidate["symbols"]}
    for symbol in baseline["symbols"]:
        if "src" not in symbol:
            continue
        old = symbol["src"]
        new = by_handle.get(symbol["h"], {}).get("src")
        if (
            new is None
            or new["lines"][0] != old["lines"][0]
            or new["text"].splitlines()[: len(old["text"].splitlines())] != old["text"].splitlines()
        ):
            raise ValueError(f"{batch}: candidate lost source prefix for {symbol['h']}")
    return (new_sites - old_sites).total()


class Declaration(NamedTuple):
    id: str
    handle: str
    path: str
    name: str
    kind: str
    line: int
    container_id: str | None


def sibling_counts(
    payload: Payload,
    handles: tuple[str, ...],
    declarations: dict[str, Declaration],
    rosters: dict[str, list[Declaration]],
    arm: str,
) -> Counter[str]:
    counts: Counter[str] = Counter()
    symbols = payload.get("symbols", [])
    if {symbol["h"] for symbol in symbols} != set(handles):
        raise ValueError(f"{arm} {handles}: missing anchor in inspection")
    seen: set[str] = set()
    for symbol in symbols:
        anchor = declarations[symbol["h"]]
        peers = [row for row in rosters[anchor.path] if row.handle != anchor.handle]
        allowed = peers[: inspection.MAX_SIBLINGS]
        if arm == "candidate":
            allowed = sorted(
                (peer for peer in peers if peer.kind != SymbolKind.IMPORT),
                key=lambda peer: (abs(peer.line - anchor.line), peer.line, peer.id),
            )[:3]
        visible = [sibling["h"] for sibling in symbol.get("siblings", [])]
        omitted = symbol.get("siblings_omitted", 0)
        if (
            len(visible) > len(allowed)
            or visible != [row.handle for row in allowed[: len(visible)]]
            or omitted != len(peers) - len(visible)
        ):
            raise ValueError(f"{arm} {anchor.handle}: sibling selection or omitted count differs")
        counts["anchors"] += 1
        counts["siblings_selected"] += len(allowed)
        counts["siblings_visible"] += len(visible)
        counts["siblings_omitted"] += omitted
        counts["imports_visible"] += sum(declarations[h].kind == SymbolKind.IMPORT for h in visible)
        counts["duplicate_siblings"] += sum(h in seen for h in visible)
        seen.update(visible)
    return counts


def _contains_handle(value: object, handle: str) -> bool:
    if isinstance(value, dict):
        return value.get("h") == handle or any(_contains_handle(v, handle) for v in value.values())
    if isinstance(value, list):
        return any(_contains_handle(v, handle) for v in value)
    return False


def replay_probes(
    index: SymbolIndex,
    root: Path,
    count: Callable[[str], int],
    declarations: dict[str, Declaration],
    probes_path: Path,
) -> Payload:
    def lookup(path: str, name: str, kind: str | None = None) -> str:
        matches = [
            row.handle
            for row in declarations.values()
            if row.path == path and row.name == name and (kind is None or row.kind == kind)
        ]
        if len(matches) != 1:
            raise ValueError(f"Expected one indexed declaration for {path} / {name}: {matches}")
        return matches[0]

    totals: dict[str, dict[str, Counter[str]]] = {}
    outcomes: list[Payload] = []
    with probes_path.open(newline="", encoding="utf-8") as source:
        for probe in csv.DictReader(source):
            path, anchor, name, kind = (probe[k] for k in ("path", "anchor", "target", "kind"))
            handles = (lookup(path, anchor),)
            target = lookup(path, name, kind)
            group = "import" if kind == SymbolKind.IMPORT else "peer_or_constant"
            group_totals = totals.setdefault(group, {arm: Counter() for arm in _ARMS})
            outcome: Payload = dict(probe)
            for arm, raw in zip(_ARMS, paired_inspect(index, root, handles), strict=True):
                available = _contains_handle(expand_sites(raw), target)
                recovery_tokens = 0
                recovered = False
                if not available:
                    recovery = orient_workspace(
                        index, OrientRequest(terms=(name,), path_scope=path), workspace_root=root
                    )
                    recovered = _contains_handle(json.loads(recovery), target)
                    recovery_tokens = count(recovery)
                metrics = {
                    "probes": 1,
                    "available": int(available),
                    "extra_calls": int(not available),
                    "unsolved": int(not (available or recovered)),
                    "inspect_tokens": count(raw),
                    "recovery_tokens": recovery_tokens,
                }
                metrics["total_tokens"] = metrics["inspect_tokens"] + recovery_tokens
                group_totals[arm].update(metrics)
                outcome[arm] = metrics
            outcomes.append(outcome)
    return {"groups": totals, "outcomes": outcomes}


def replay(root: Path, count: Callable[[str], int], probes_path: Path) -> Payload:
    database = db_path(root)
    targets = mixed_targets(database)
    if len(targets) != 232:
        raise ValueError(
            f"Expected 232 mixed-caller targets on the pinned corpus, got {len(targets)}"
        )
    index = SymbolIndex(database)
    with index.read_session() as reads:
        rows = [
            Declaration(*row)
            for row in reads.connection.execute(
                """
                SELECT id, handle, file_path, name, kind, start_line, container_id
                FROM symbols ORDER BY start_line, id
                """
            )
        ]
    declarations = {row.handle: row for row in rows}
    rosters: dict[str, list[Declaration]] = {}
    for row in rows:
        if row.container_id is None:
            rosters.setdefault(row.path, []).append(row)

    samples: Payload = {}
    for size in (1, 3):
        totals: dict[str, Counter[str]] = {arm: Counter() for arm in _ARMS}
        evidence_added = 0
        for start in range(0, len(targets) - size + 1, size):
            handles = tuple(handle for handle, _ in targets[start : start + size])
            raw_pair = paired_inspect(index, root, handles)
            baseline, candidate = [expand_sites(raw) for raw in raw_pair]
            evidence_added += compare_evidence(baseline, candidate, handles)
            for arm, raw, payload in zip(_ARMS, raw_pair, (baseline, candidate), strict=True):
                totals[arm].update(sibling_counts(payload, handles, declarations, rosters, arm))
                totals[arm]["tokens"] += count(raw)
                totals[arm]["relation_sites"] += payload["coverage"]["relations_returned"]
                totals[arm]["hypotheses"] += sum(
                    len(symbol.get("hypotheses", [])) for symbol in payload["symbols"]
                )
                totals[arm]["source_prefixes"] += sum(
                    "src" in symbol for symbol in payload["symbols"]
                )
        samples[str(size)] = {
            "requests": len(targets) // size,
            "candidate_evidence_added": evidence_added,
            **totals,
        }
    return {
        "inspection": samples,
        "probes": replay_probes(index, root, count, declarations, probes_path),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    encoding = import_module("tiktoken").get_encoding("o200k_base")
    print(
        json.dumps(
            replay(
                args.workspace.resolve(),
                lambda raw: len(encoding.encode_ordinary(raw)),
                Path(__file__).with_name("probes.csv"),
            ),
            indent=2,
        )
    )
