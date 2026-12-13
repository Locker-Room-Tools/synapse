"""Check the pinned Git labels and replay loss of review tables. See DIFF43.md."""

import ast
import json
import os
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from research.navigation.change_impact import Details, compact, impact, review
from research.navigation.review_cases import CASES, Case, Chain
from research.navigation.review_replay import bounded
from synapse.core.index import SymbolIndex
from synapse.core.indexing import index_workspace
from synapse.core.navigation import estimate_tokens
from synapse.core.workspace import db_file_path

type Line = tuple[str, str, int, str]


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args])


def oracle(root: Path, base: str, names: set[str]) -> tuple[dict[str, str], set[Line]]:
    """Intersect Git hunk coordinates with top-level functions and immediate methods."""
    paths: dict[str, str] = {}
    lines = set()
    for path in git(root, "diff", "--name-only", base, "--", "src").decode().splitlines():
        if not path.endswith(".py"):
            continue
        patch = git(
            root,
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--diff-algorithm=myers",
            "-U0",
            base,
            "--",
            path,
        )
        hunks = re.findall(rb"^@@ -(\d+),?(\d*) \+(\d+),?(\d*) @@", patch, re.M)
        for offset, side in ((0, "before"), (2, "after")):
            text = git(root, "show", f"{base}:{path}") if not offset else (root / path).read_bytes()
            source = text.decode().splitlines(keepends=True)
            changed = {
                n
                for h in hunks
                for n in range(int(h[offset]), int(h[offset]) + int(h[offset + 1] or "1"))
            }
            for node in ast.parse(text).body:
                for item in node.body if isinstance(node, ast.ClassDef) else [node]:
                    if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    name = (
                        f"{node.name}.{item.name}" if isinstance(node, ast.ClassDef) else item.name
                    )
                    if name in names:
                        assert paths.setdefault(name, path) == path and item.end_lineno
                        for number in changed.intersection(range(item.lineno, item.end_lineno + 1)):
                            lines.add((name, side, number, source[number - 1]))
    assert paths.keys() == names
    return paths, lines


def replay(
    first: str, details: Details, targets: list[int], *, lose_after: int | None = None
) -> tuple[Counter[str], set[Line], list[Chain]]:
    data = json.loads(first)
    counts: Counter[str] = Counter(
        calls=1, replies=estimate_tokens(first), inputs=estimate_tokens("--compact")
    )
    groups = list(data["groups"])
    sites: list[list[Any]] = []
    lines: set[Line] = set()
    chains: list[Chain] = []

    def record(target: int, witness: list[list[Any]]) -> None:
        for _, _, group in witness:
            _, resolution, _, usage = groups[group]
            assert resolution in ("exact", "scoped") and usage == "invocation"
        name = data["symbols"][target][2]
        chains.append((name, tuple((groups[g][0], line) for _, line, g in witness)))

    for tier in ("direct", "indirect"):
        for target, witness in data[tier]:
            record(target, witness)
            for site in witness:
                if site not in sites:
                    sites.append(site)
    selectors = list(map(str, targets))
    cursor: str | None = None
    while selectors or cursor:
        if selectors:
            request = selectors[:8]
            del selectors[:8]
        else:
            assert cursor
            request = [cursor]
        local = lose_after == counts["calls"]
        args = ["--review", details.snapshot, *request]
        if local:
            groups.clear()
            sites.clear()
            args.append("--local-tables")
        counts["inputs"] += estimate_tokens(" ".join(args))
        raw = bounded(review(first, details, details.snapshot, request, local_tables=local))
        batch = json.loads(raw)
        assert batch["snapshot"] == details.snapshot and "path_gap" not in batch
        counts["replies"] += estimate_tokens(raw)
        counts["calls"] += 1
        assert counts["calls"] < 100
        if batch.get("local_tables"):
            groups.clear()
            sites.clear()
        if "site_start" in batch:
            assert batch["site_start"] == len(sites) and batch["group_start"] == len(groups)
            groups.extend(batch["groups"])
            sites.extend(batch["sites"])
        if any("indirect" in row for row in batch["rows"]):
            cursor = batch.get("next_paths")
            assert bool(cursor) == any(row["indirect_omitted"] for row in batch["rows"])
        for row in batch["rows"]:
            target = row["symbol"]
            for ids in row.get("indirect", []):
                record(target, [sites[j] for j in ids])
                counts["additional"] += 1
            for side, page in row.get("source", {}).items():
                assert page["lines"] and "gap" not in page
                for number, content in page["lines"]:
                    entry = data["symbols"][target][2], side, number, content
                    assert entry not in lines
                    lines.add(entry)
                if page["remaining"]:
                    selectors.append(f"{target}:{side}:{page['next']}")
    return counts, lines, chains


def score(root: Path, sha: str, first: str, details: Details, case: Case) -> None:
    data = json.loads(first)
    expected = {name: label for label, names in case.changes.items() for name in names.split()}
    paths, wanted = oracle(root, case.base, set(expected))
    actual = {}
    targets = []
    for i, (file_id, kind, name, change, *_) in enumerate(data["symbols"]):
        path = data["files"][file_id][0]
        if path.startswith("src/") and kind in ("function", "method"):
            actual[name] = change
            assert paths.get(name) == path and change == expected[name]
            targets.append(i)
    for name in sorted(expected.keys() - actual.keys()):
        print(sha, "missing", name)
    # First select rows with hand-labelled paths, then fill up to the batch cap.
    labelled = {name for name, _ in case.chains}
    targets.sort(key=lambda i: data["symbols"][i][2] not in labelled)
    targets = targets[:8]
    selected = {data["symbols"][i][2] for i in targets}
    assert labelled <= selected
    wanted = {line for line in wanted if line[0] in selected}
    normal, lines, chains = replay(first, details, targets)
    local, recovered, decoded = replay(first, details, targets, lose_after=1)
    assert recovered == lines and decoded == chains
    if normal["calls"] > 2:
        late, recovered, decoded = replay(first, details, targets, lose_after=2)
        assert recovered == lines and decoded == chains
        print(sha, "loss after batch", dict(late))
    hints = {
        (data["symbols"][i][2], ((data["groups"][group][0], line),))
        for i, [(_, line, group)] in data["unverified"]
    }
    missing = set(case.chains) - set(chains)
    for chain in sorted(missing):
        print(sha, "hint" if chain in hints else "no match", chain)
    for label, delta in (("missed", wanted - lines), ("extra", lines - wanted)):
        if delta:
            print(sha, label, sorted((name, side, line) for name, side, line, _ in delta)[:15])
    print(
        sha,
        len(actual),
        len(expected),
        len(targets),
        len(lines & wanted),
        len(wanted),
        len(lines),
        len(case.chains) - len(missing),
        len(case.chains),
        len(missing & hints),
        estimate_tokens(first),
        dict(normal),
        dict(local),
        flush=True,
    )


def main() -> None:
    os.environ.update(GIT_ALLOW_PROTOCOL="file", SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
    print(
        "sha labels expected rows matched_lines git_lines shown_lines paths known hints compact "
        "normal local"
    )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        git(Path.cwd(), "clone", "-q", "--no-checkout", str(Path.cwd()), str(root))
        for sha, case in CASES.items():
            git(root, "-c", "core.hooksPath=/dev/null", "checkout", "-q", "--detach", sha)
            os.environ["SYNAPSE_DATA_DIR"] = str(Path(tmp) / sha)
            index_workspace(root)
            details = Details()
            result = impact(
                root, case.base, SymbolIndex(db_file_path(root), read_only=True), details
            )
            score(root, sha, bounded(compact(result, details.snapshot)), details, case)


if __name__ == "__main__":
    main()
