"""Replay four sibling selections against an existing, pinned corpus index."""

import argparse
import csv
import json
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from importlib import import_module
from itertools import zip_longest
from pathlib import Path
from typing import Any, Literal, NamedTuple
from unittest.mock import patch

from research.inspect_replay import expand_sites, mixed_targets
from synapse.core.index import ReadProjections, SymbolIndex, symbol_handle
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
_BUILD_SELECTED = inspection._build_selected
Arm = Literal["baseline", "nearest", "mixed", "structural"]
_ARMS: tuple[Arm, ...] = ("baseline", "nearest", "mixed", "structural")
Payload = dict[str, Any]
SiteIdentity = tuple[object, ...]


def select_siblings(
    reads: ReadProjections, anchor: Symbol, arm: Arm, relation_ids: set[str]
) -> list[Symbol]:
    """Get the candidate peers without projecting the full file roster."""
    non_imports = [
        row[0]
        for row in reads.connection.execute(
            """
            SELECT id FROM symbols
            WHERE file_id = (SELECT id FROM files WHERE path = :path)
              AND container_id IS NULL AND kind != :import_kind AND id != :anchor
            ORDER BY CASE WHEN :structural
                     THEN id IN (SELECT value FROM json_each(:relation_ids)) END,
                     CASE WHEN :structural THEN kind != :anchor_kind END,
                     abs(start_line - :line), start_line, id
            LIMIT 3
            """,
            {
                "path": anchor.file_path,
                "import_kind": SymbolKind.IMPORT,
                "anchor": anchor.id,
                "structural": arm == "structural",
                "relation_ids": json.dumps(sorted(relation_ids)),
                "anchor_kind": anchor.kind,
                "line": anchor.start_line,
            },
        )
    ]
    imports = []
    if arm in ("mixed", "structural"):
        imports = [
            row[0]
            for row in reads.connection.execute(
                """
                SELECT id FROM symbols
                WHERE file_id = (SELECT id FROM files WHERE path = ?)
                  AND container_id IS NULL AND kind = ? AND id != ?
                ORDER BY CASE WHEN ? THEN abs(start_line - ?) END, start_line, id
                LIMIT 2
                """,
                (
                    anchor.file_path,
                    SymbolKind.IMPORT,
                    anchor.id,
                    arm == "structural",
                    anchor.start_line,
                ),
            )
        ]
    ids = [id_ for pair in zip_longest(non_imports, imports) for id_ in pair if id_ is not None]
    symbols = reads.get_symbols_by_ids(ids)
    return [symbols[id_] for id_ in ids]


class Inspection(NamedTuple):
    raw: str
    selected_siblings: dict[str, list[str]]
    relation_ids: dict[str, set[str]]


def inspect_arm(index: SymbolIndex, root: Path, handles: tuple[str, ...], arm: Arm) -> Inspection:
    selected_siblings: dict[str, list[str]] = {}
    relation_ids: dict[str, set[str]] = {}

    def build(
        reads: ReadProjections,
        request_keys: tuple[str, ...],
        workspace_root: Path,
        focus: inspection.InspectFocus = "default",
    ) -> inspection._Evidence:
        evidence = _BUILD_SELECTED(reads, request_keys, workspace_root, focus)
        for item in evidence.selected:
            endpoints = {
                group.endpoint.id
                for group in (*item.callers, *item.callees, *item.refs_in, *item.refs_out)
                if group.endpoint is not None
            }
            relation_ids[item.handle] = endpoints
            if arm != "baseline":
                item.siblings = select_siblings(reads, item.symbol, arm, endpoints)
            selected_siblings[item.handle] = [symbol_handle(peer.id) for peer in item.siblings]
        return evidence

    with patch.object(inspection, "_build_selected", build):
        raw = inspect_symbols(index, InspectRequest(symbols=handles), workspace_root=root)
    return Inspection(raw, selected_siblings, relation_ids)


def relation_sites(payload: Payload) -> tuple[Counter[SiteIdentity], Counter[SiteIdentity]]:
    files = payload.get("files", [])

    def location(entry: Payload) -> tuple[str | None, int | None]:
        path = files[entry["f"]] if "f" in entry else None
        return path, entry.get("l")

    def sites(rows: list[Payload], prefix: SiteIdentity) -> Iterator[SiteIdentity]:
        for site in rows:
            yield (*prefix, *location(site), site.get("res"), site.get("conf"), site.get("use"))

    relations: Counter[SiteIdentity] = Counter()
    hypotheses: Counter[SiteIdentity] = Counter()
    for symbol in payload.get("symbols", []):
        for direction in _GROUPS:
            for group in symbol.get(direction, []):
                endpoint = (group.get("h"), group.get("n"), *location(group))
                relations.update(sites(group["sites"], (symbol["h"], direction, *endpoint)))
        hypotheses.update(sites(symbol.get("hypotheses", []), (symbol["h"],)))
    return relations, hypotheses


def compare_evidence(
    baseline: Payload, candidate: Payload, batch: tuple[str, ...], arm: Arm
) -> Counter[str]:
    old_relations, old_hypotheses = relation_sites(baseline)
    new_relations, new_hypotheses = relation_sites(candidate)
    if lost := old_relations - new_relations:
        raise ValueError(f"{arm} {batch}: lost relation sites: {lost}")
    if lost := old_hypotheses - new_hypotheses:
        raise ValueError(f"{arm} {batch}: lost hypotheses: {lost}")
    by_handle = {symbol["h"]: symbol for symbol in candidate["symbols"]}
    for symbol in baseline["symbols"]:
        if "src" not in symbol:
            continue
        old = symbol["src"]
        old_lines = old["text"].splitlines()
        new = by_handle.get(symbol["h"], {}).get("src")
        if (
            new is None
            or new["lines"][0] != old["lines"][0]
            or new["lines"][1] < old["lines"][1]
            or new["text"].splitlines()[: len(old_lines)] != old_lines
        ):
            raise ValueError(f"{arm} {batch}: lost source prefix for {symbol['h']}")
    return Counter(
        relation_sites_added=(new_relations - old_relations).total(),
        hypotheses_added=(new_hypotheses - old_hypotheses).total(),
    )


class Declaration(NamedTuple):
    id: str
    handle: str
    path: str
    name: str
    kind: str
    line: int
    container_id: str | None


def expected_siblings(
    peers: list[Declaration], anchor: Declaration, arm: Arm, relation_ids: set[str]
) -> list[Declaration]:
    if arm == "baseline":
        return peers[: inspection.MAX_SIBLINGS]

    def distance(peer: Declaration) -> tuple[int, int, str]:
        return abs(peer.line - anchor.line), peer.line, peer.id

    non_imports = [peer for peer in peers if peer.kind != SymbolKind.IMPORT]
    if arm == "structural":
        non_imports.sort(
            key=lambda peer: (peer.id in relation_ids, peer.kind != anchor.kind, distance(peer))
        )
    else:
        non_imports.sort(key=distance)
    selected = non_imports[:3]
    if arm in ("mixed", "structural"):
        imports = [peer for peer in peers if peer.kind == SymbolKind.IMPORT]
        if arm == "structural":
            imports.sort(key=distance)
        for slot, peer in enumerate(imports[:2]):
            selected.insert(2 * slot + 1, peer)
    return selected


def sibling_counts(
    payload: Payload,
    run: Inspection,
    handles: tuple[str, ...],
    declarations: dict[str, Declaration],
    rosters: dict[str, list[Declaration]],
    arm: Arm,
) -> Counter[str]:
    counts: Counter[str] = Counter()
    symbols = payload.get("symbols", [])
    if tuple(symbol["h"] for symbol in symbols) != handles:
        raise ValueError(f"{arm} {handles}: order or identity of inspection anchors differs")
    seen: set[str] = set()
    for symbol in symbols:
        anchor = declarations[symbol["h"]]
        peers = [row for row in rosters.get(anchor.path, []) if row.handle != anchor.handle]
        allowed = expected_siblings(peers, anchor, arm, run.relation_ids[anchor.handle])
        visible = [sibling["h"] for sibling in symbol.get("siblings", [])]
        omitted = symbol.get("siblings_omitted", 0)
        if (
            run.selected_siblings[anchor.handle] != [row.handle for row in allowed]
            or visible != [row.handle for row in allowed[: len(visible)]]
            or omitted != len(peers) - len(visible)
        ):
            raise ValueError(f"{arm} {anchor.handle}: sibling selection or omitted count differs")
        endpoints = {group.get("h") for key in _GROUPS for group in symbol.get(key, [])}
        counts["anchors"] += 1
        counts["siblings_selected"] += len(allowed)
        counts["siblings_visible"] += len(visible)
        counts["siblings_omitted"] += omitted
        counts["imports_visible"] += sum(declarations[h].kind == SymbolKind.IMPORT for h in visible)
        counts["non_imports_visible"] += sum(
            declarations[h].kind != SymbolKind.IMPORT for h in visible
        )
        counts["relation_overlap"] += sum(h in endpoints for h in visible)
        counts["duplicate_siblings"] += sum(h in seen for h in visible)
        seen.update(visible)
    return counts


def _contains_handle(value: object, handle: str) -> bool:
    if isinstance(value, dict):
        return value.get("h") == handle or any(_contains_handle(v, handle) for v in value.values())
    if isinstance(value, list):
        return any(_contains_handle(v, handle) for v in value)
    return False


@dataclass(frozen=True, slots=True)
class Corpus:
    index: SymbolIndex
    root: Path
    declarations: dict[str, Declaration]
    rosters: dict[str, list[Declaration]]


def measure_inspections(
    corpus: Corpus, handles: tuple[str, ...], count: Callable[[str], int]
) -> Iterator[tuple[Arm, Payload, Counter[str]]]:
    baseline_run = inspect_arm(corpus.index, corpus.root, handles, "baseline")
    baseline = expand_sites(baseline_run.raw)
    for arm in _ARMS:
        run = (
            baseline_run
            if arm == "baseline"
            else inspect_arm(corpus.index, corpus.root, handles, arm)
        )
        payload = baseline if arm == "baseline" else expand_sites(run.raw)
        if run.relation_ids != baseline_run.relation_ids:
            raise ValueError(f"{arm} {handles}: pre-budget relation endpoints differ")
        metrics = sibling_counts(payload, run, handles, corpus.declarations, corpus.rosters, arm)
        metrics.update(compare_evidence(baseline, payload, handles, arm))
        metrics["tokens"] = count(run.raw)
        metrics["relation_sites"] = payload["coverage"]["relations_returned"]
        metrics["hypotheses"] = sum(
            len(symbol.get("hypotheses", [])) for symbol in payload["symbols"]
        )
        metrics["source_prefixes"] = sum("src" in symbol for symbol in payload["symbols"])
        metrics["source_lines"] = sum(
            len(symbol["src"]["text"].splitlines())
            for symbol in payload["symbols"]
            if "src" in symbol
        )
        yield arm, payload, metrics


def replay_probes(corpus: Corpus, count: Callable[[str], int], probes_path: Path) -> Payload:
    def lookup(path: str, name: str, kind: str | None = None) -> str:
        matches = [
            row.handle
            for row in corpus.declarations.values()
            if row.path == path and row.name == name and (kind is None or row.kind == kind)
        ]
        if len(matches) != 1:
            raise ValueError(f"Expected one indexed declaration for {path} / {name}: {matches}")
        return matches[0]

    totals: dict[str, dict[Arm, Counter[str]]] = {}
    outcomes: list[Payload] = []
    with probes_path.open(newline="", encoding="utf-8") as source:
        for probe in csv.DictReader(source):
            path, anchor, name, kind = (probe[k] for k in ("path", "anchor", "target", "kind"))
            handles = (lookup(path, anchor),)
            target = lookup(path, name, kind)
            group = "import" if kind == SymbolKind.IMPORT else "peer_or_constant"
            group_totals = totals.setdefault(group, {arm: Counter() for arm in _ARMS})
            outcome: Payload = dict(probe)
            for arm, payload, inspection_metrics in measure_inspections(corpus, handles, count):
                available = _contains_handle(payload, target)
                recovery_tokens = 0
                recovered = False
                if not available:
                    recovery = orient_workspace(
                        corpus.index,
                        OrientRequest(terms=(name,), path_scope=path),
                        workspace_root=corpus.root,
                    )
                    recovered = _contains_handle(json.loads(recovery), target)
                    recovery_tokens = count(recovery)
                metrics = {
                    "probes": 1,
                    "available": int(available),
                    "extra_calls": int(not available),
                    "unsolved": int(not (available or recovered)),
                    "inspect_tokens": inspection_metrics["tokens"],
                    "recovery_tokens": recovery_tokens,
                    "total_tokens": inspection_metrics["tokens"] + recovery_tokens,
                }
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
    corpus = Corpus(index, root, declarations, rosters)

    samples: Payload = {}
    for size in (1, 3):
        totals: dict[Arm, Counter[str]] = {arm: Counter() for arm in _ARMS}
        for start in range(0, len(targets) - size + 1, size):
            handles = tuple(handle for handle, _ in targets[start : start + size])
            for arm, _, metrics in measure_inspections(corpus, handles, count):
                totals[arm].update(metrics)
        samples[str(size)] = {"requests": len(targets) // size, **totals}
    return {
        "inspection": samples,
        "probes": replay_probes(corpus, count, probes_path),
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
