"""Freeze independent Go compiler labels before either navigation replay."""

import hashlib
import json
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from research.navigation.flows52 import Graph, Node, Pair, tasks

PROJECTS = {
    "uuid": "github.com/google/uuid@v1.6.0",
    "pflag": "github.com/spf13/pflag@v1.0.9",
    "websocket": "github.com/gorilla/websocket@v1.5.3",
}
LOCK = Path(__file__).with_name("go21.json")
type Sites = dict[Pair, set[tuple[int, int]]]
type Case = tuple[str, Pair]


def reachable(graph: Graph, start: Node) -> set[Node]:
    seen = {start}
    pending = [start]
    while pending:
        for target in graph.get(pending.pop(), {}):
            if target not in seen:
                pending.append(target)
                seen.add(target)
    return seen


def corpus(labels: bytes) -> tuple[Sites, list[Case]]:
    graph: Graph = {}
    sites: Sites = defaultdict(set)
    targets: dict[str, set[Node]] = defaultdict(set)
    uses: list[tuple[str, Node, str]] = []
    for line in labels.splitlines():
        row = json.loads(line)
        for call in row["sites"]:
            if call["Caller"] < 0:
                continue
            start: Node = row["file"], call["Caller"]
            uses.append((call["Kind"], start, call["Name"]))
            if t := call["Target"]:
                end: Node = t["File"], t["Offset"]
                targets[call["Name"]].add(end)
                graph.setdefault(start, {}).setdefault(end, set()).add(call["Line"])
                sites[start, end].add((call["Line"], call["Column"]))
    cases: list[Case] = [("positive", pair) for pair in tasks(graph, None)]
    # Only use a same-name decoy if no static route reaches it at any depth.
    taken: set[Pair] = set()
    for category in ("interface", "external", "method"):
        decoys: set[Pair] = set()
        for kind, caller, name in uses:
            if kind == category and name in targets:
                decoys.update((caller, t) for t in targets[name] - reachable(graph, caller))
        for pair in sorted(decoys - taken)[:8]:
            cases.append((category, pair))
            taken.add(pair)
    return dict(sites), cases


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fingerprint(root: Path, labels: bytes) -> dict[str, object]:
    files = sorted(p for p in root.rglob("*") if p.is_file())
    inputs = [(p.relative_to(root).as_posix(), digest(p.read_bytes())) for p in files]
    _, cases = corpus(labels)
    return dict(
        tree=digest(json.dumps(inputs).encode()),
        labels=digest(labels),
        active=[json.loads(line)["file"] for line in labels.splitlines()],
        order=digest(json.dumps(cases).encode()),
        counts=dict(Counter(k for k, _ in cases)),
    )


def freeze(folder: Path) -> None:
    cache = Path(subprocess.check_output(["go", "env", "GOMODCACHE"], text=True).strip())
    config = subprocess.check_output(
        ["go", "env", "-json", "GOOS", "GOARCH", "GOVERSION", "CGO_ENABLED", "GOFLAGS"], text=True
    )
    checker = Path(__file__).parents[1] / "engine/graph48.go"
    binary = folder / "labels"
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run(["go", "build", "-o", binary, checker], check=True)
    lock = json.loads(LOCK.read_bytes())
    assert lock["go"] == json.loads(config) and lock["checker"] == digest(checker.read_bytes())
    assert list(lock) == ["go", "checker", *PROJECTS]
    for name, pin in PROJECTS.items():
        root = folder / "roots" / name
        if not root.exists():
            shutil.copytree(cache / pin, root)
        listing = subprocess.check_output(
            ["go", "list", "-mod=readonly", "-deps", "-export", "-json", "./..."], cwd=root
        )
        labels = subprocess.check_output([binary], cwd=root, input=listing)
        assert labels == subprocess.check_output([binary], cwd=root, input=listing)
        record = fingerprint(root, labels)
        assert lock[name] == dict(pin=pin, **record), f"{name} inputs, labels or order changed"
        print(name, record["counts"], record["order"])
        (folder / f"{name}.labels").write_bytes(labels)


if __name__ == "__main__":
    freeze(Path(sys.argv[1]).resolve())
