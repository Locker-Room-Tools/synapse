"""Exercise live provider traversal against the frozen cycle 13 route files."""

import argparse
import json
import os
import subprocess
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from threading import Event, Lock
from time import monotonic, sleep
from unittest.mock import patch

from research.navigation.cargo09 import capture
from research.navigation.native10 import inputs
from research.navigation.native12 import selected_calls, settings
from research.navigation.paths13 import (
    Batch,
    Hop,
    Pair,
    Routes,
    edit_searcher,
    inventory,
    questions,
    replay,
    score,
)
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import InspectRequest, inspect_backend_path
from synapse.core.semantics import RustProducer, Snapshot
from synapse.core.watch import SemanticWorkspace
from synapse.core.workspace import db_path


def live(root: Path, host: SemanticWorkspace, snap: Snapshot, pairs: list[Pair]) -> Routes:
    index = SymbolIndex(db_path(root), read_only=True)
    routes: Routes = []
    for pair in pairs:
        request = InspectRequest(pair, mode="path")
        wire = inspect_backend_path(index, request, workspace_root=root, workspace=host)
        assert len(wire) <= request.token_budget * 4
        reply = json.loads(wire)
        coverage = reply["coverage"]
        assert not coverage["exhaustive"] and coverage["generation"] == snap.generation
        assert coverage["provider"] == snap.provider and coverage["version"] == snap.version
        if reply["status"] == "not-found":
            routes.append([])
            continue
        assert reply["status"] == "found"
        nodes = [n["h"] for n in reply["nodes"]]
        assert (nodes[0], nodes[-1]) == pair and 1 <= len(reply["hops"]) <= coverage["max_hops"]
        path: list[Hop] = []
        for a, b, site in zip(nodes[:-1], nodes[1:], reply["hops"], strict=True):
            assert site["res"] == "backend" and "conf" not in site
            path.append((a, b, site["file"], site["line"], (site["column"],)))
        routes.append(path)
    return routes


def run(
    folder: Path,
    binary: Path,
    history: Path,
    baseline: Path,
    root: Path,
    crate: str,
    producer: RustProducer | None = None,
) -> None:
    version = (
        subprocess.check_output([binary, "--version"], text=True)
        .strip()
        .removeprefix("rust-analyzer ")
    )
    lock = Lock()
    build = settings("default")
    assert not index_workspace(root).failed_files
    selected: dict[str, dict[int, int]] = {}
    if producer is None:
        _, _, selected = inventory(root, crate, inputs(root))

    def observe() -> tuple[str, dict[str, bytes]]:
        with lock:
            return build, inputs(root)

    def produce(snap: Snapshot, data: Mapping[str, bytes], cancel: Event) -> Batch:
        if producer is not None:
            facts = producer(snap, data, cancel)
            print(
                "sites",
                len(facts),
                "files",
                len({f for f, _ in facts}),
                dict(Counter(f.role for group in facts.values() for f in group)),
                flush=True,
            )
            return facts
        return selected_calls(folder, binary, snap.generation, snap, data, cancel, selected)

    host = SemanticWorkspace(
        root, provider="rust-analyzer", version=version, inputs=observe, produce=produce
    )
    generations = set()
    with host.watch(events=False):
        for stage in ["default", "edited", "windows"] if crate == "memchr" else ["default"]:
            prefix = crate + "." + stage
            with lock:
                if stage == "edited":
                    edit_searcher(root)
                    assert not index_workspace(root).failed_files
                if stage == "windows":
                    build = settings("windows")
                sources = inputs(root)
                symbols, _, selected = inventory(
                    root, crate, sources, symbols_only=producer is not None
                )
            pairs = questions(history, crate, symbols)
            structural = replay(root, pairs, None)
            deadline = monotonic() + 180
            while (snap := host.current()) is None:
                if host.error or monotonic() > deadline:
                    raise RuntimeError(host.error or "provider timeout")
                sleep(0.05)
            assert snap.generation not in generations and snap.build == build
            generations.add(snap.generation)
            paths = live(root, host, snap, pairs)
            labels = folder / (prefix + ".labels")
            with patch.dict(os.environ, CARGO_BUILD_TARGET=json.loads(build)["cargo"]["target"]):
                capture(root, labels, False, True)
            assert inputs(root) == sources and host.current() == snap
            report = score(labels, symbols, sources, paths)
            print(prefix, report, flush=True)
            assert report["unsupported"] == 0
            for arm, routes in (("structural", structural), ("provider", paths)):
                payload = json.dumps(list(zip(pairs, routes, strict=True)))
                name = f"{prefix}.{arm}.json"
                (folder / name).write_text(payload)
                reference = (baseline / name).read_text()
                if producer is not None and arm == "provider":
                    old = json.loads(reference)
                    new = json.loads(payload)
                    assert [p for p, _ in old] == [p for p, _ in new]
                    print(
                        prefix,
                        "changed",
                        [i for i, (a, b) in enumerate(zip(old, new, strict=True)) if a != b],
                        flush=True,
                    )
                    assert all(not a[1] or b[1] for a, b in zip(old, new, strict=True))
                else:
                    assert payload == reference, name
            assert replay(root, pairs, None) == structural
    assert host.calls() is None and replay(root, pairs, None) == structural
    print(crate, "structural parity after shutdown", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs=4, type=Path)
    parser.add_argument("crates", nargs="*")
    parser.add_argument("--producer", metavar=("NODE", "DECODER_ROOT"), nargs=2, type=Path)
    args = parser.parse_args()
    folder, binary, history, baseline = (p.resolve() for p in args.paths)
    producer = (
        RustProducer(binary, *(p.resolve() for p in args.producer)) if args.producer else None
    )
    assert folder != baseline
    for crate in args.crates or ["memchr", "matchit"]:
        (source,) = (baseline / "crates").glob(crate + "-[0-9]*")
        with TemporaryDirectory() as temp:
            root = copytree(source, Path(temp).resolve() / source.name)
            run(folder, binary, history, baseline, root, crate, producer)
