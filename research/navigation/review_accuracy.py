"""Check the pinned Git labels and replay loss of review tables. See DIFF43.md through DIFF45.md."""

import ast
import json
import os
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from research.navigation.change_impact import Details, compact, factory_hints, impact, review
from research.navigation.review_cases import CASES, FILE_CASES, Case, Chain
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
    first: str,
    details: Details,
    targets: list[int],
    *,
    lose_after: int | None = None,
    symbol_page: str = "",
) -> tuple[Counter[str], set[Line], list[Chain]]:
    data = json.loads(first)
    prefix = f"--page {symbol_page} " if symbol_page else ""
    counts: Counter[str] = Counter(
        calls=1, replies=estimate_tokens(first), inputs=estimate_tokens(prefix + "--compact")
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
        counts["inputs"] += estimate_tokens(prefix + " ".join(args))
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
            assert name not in actual
            actual[name] = change
            assert paths.get(name) == path and change == expected[name]
            targets.append(i)
    for name in sorted(expected.keys() - actual.keys()):
        print(sha, "missing", name)
    # First select rows with hand-labelled paths, then fill up to the batch cap.
    labelled = {name for name, _ in case.chains}
    targets.sort(key=lambda i: data["symbols"][i][2] not in labelled)
    targets, rest = targets[:8], targets[8:]
    selected = {data["symbols"][i][2] for i in targets}
    assert labelled <= selected
    all_lines = wanted
    wanted = {line for line in wanted if line[0] in selected}
    normal, lines, chains = replay(first, details, targets)
    assert lines == wanted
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
    raw_hints = bounded(factory_hints(first, details, details.snapshot))
    leads = json.loads(raw_hints)
    candidates: set[Chain] = set()
    for lead in leads["unverified"]:
        for cls, target, via in lead["targets"]:
            assert cls in {name for name, _ in lead["returns"]}
            file_id, _, name, *_ = data["symbols"][target]
            assert data["files"][file_id][0] == lead["module"]
            sites = [(lead["file"], lead["line"])]
            if via is not None:
                sites.append((lead["module"], via))
            candidates.add((name, tuple(sites)))
    print(
        sha,
        "factory candidates",
        len(candidates),
        "missing matched",
        len(missing & candidates),
        "reply",
        estimate_tokens(raw_hints),
        "selector",
        estimate_tokens("--factories " + details.snapshot),
        "limits",
        leads["coverage"]["limits"],
    )
    for chain in sorted(missing):
        print(
            sha,
            "hint" if chain in hints else "factory" if chain in candidates else "no match",
            chain,
        )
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

    if rest:
        cost, recovered, _ = replay(first, details, rest)
        cost.subtract(
            dict(calls=1, replies=estimate_tokens(first), inputs=estimate_tokens("--compact"))
        )
        assert recovered == {line for line in all_lines - wanted if line[0] in actual}
        print(sha, "other visible", len(rest), len(recovered), dict(cost))

    needed = expected.keys() - actual.keys()
    cursors = [
        token
        for i, token in data.get("next_symbols", {}).items()
        if data["files"][int(i)][0].startswith("src/")
    ]
    assert not needed or cursors
    if cursors:
        page = ",".join(cursors)
        index = SymbolIndex(db_file_path(root), read_only=True)
        more = Details()
        report = impact(root, case.base, index, more, page=page)
        raw = bounded(compact(report, more.snapshot))
        resumed = json.loads(raw)
        extra = []
        for i, (file_id, kind, name, change, *_) in enumerate(resumed["symbols"]):
            if kind in ("function", "method"):
                assert name in needed and change == expected[name]
                assert resumed["files"][file_id][0] == paths[name]
                extra.append(i)
        assert not resumed.get("next_symbols")
        assert {resumed["symbols"][i][2] for i in extra} == needed
        cost, recovered, _ = replay(raw, more, extra, symbol_page=page)
        assert recovered == {line for line in all_lines if line[0] in needed}
        print(sha, "resumed", len(extra), len(recovered), estimate_tokens(raw), dict(cost))


def mixed(root: Path) -> None:
    """Combine exact historical blobs, staging just the two moves."""
    root.mkdir()
    git(root, "init", "-q")
    lines: set[Line] = set()
    labels = {}
    for case in FILE_CASES:
        if case.before:
            path = root / case.before
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(git(Path.cwd(), "show", f"{case.commit}^:{case.before}"))
    git(root, "add", ".")
    git(
        root,
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "user.name=Replay",
        "-c",
        "user.email=replay@example.org",
        "commit",
        "-qm",
        "base",
        "--no-gpg-sign",
    )
    for case in FILE_CASES:
        if case.before:
            (root / case.before).unlink()
        if case.after:
            path = root / case.after
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(git(Path.cwd(), "show", f"{case.commit}:{case.after}"))
            if not case.untracked:
                assert case.before
                git(root, "add", "--", case.before, case.after)
        for name, (change, before, after) in case.functions.items():
            labels[name] = ([case.before, case.after], change)
            for side, numbers, file in (
                ("before", before, case.before),
                ("after", after, case.after),
            ):
                if not numbers:
                    continue
                assert file
                content = (
                    git(root, "show", "HEAD:" + file)
                    if side == "before"
                    else (root / file).read_bytes()
                )
                text = content.decode().splitlines(keepends=True)
                lines.update((name, side, n, text[n - 1]) for n in numbers)
    assert git(root, "ls-files", "--others", "--exclude-standard").decode().splitlines() == [
        case.after for case in FILE_CASES if case.untracked
    ]
    os.environ["SYNAPSE_DATA_DIR"] = str(root.parent / "mixed-index")
    index_workspace(root)
    details = Details()
    result = impact(root, "HEAD", SymbolIndex(db_file_path(root), read_only=True), details)
    first = bounded(compact(result, details.snapshot))
    data = json.loads(first)
    targets = []
    actual = {}
    for i, (file_id, kind, name, change, *_) in enumerate(data["symbols"]):
        if kind in ("function", "method"):
            assert name not in actual
            actual[name] = (data["files"][file_id][0], change)
            if change != "moved":
                targets.append(i)
    counts, shown, _ = replay(first, details, targets)
    print(
        "mixed",
        sum(labels.get(k) == v for k, v in actual.items()),
        len(labels),
        len(actual),
        len(lines & shown),
        len(lines),
        len(shown),
        dict(counts),
    )
    print("mixed omitted", sorted(labels.keys() - actual.keys()))
    if data.get("next_symbols"):
        page = ",".join(data["next_symbols"].values())
        more = Details()
        result = impact(
            root, "HEAD", SymbolIndex(db_file_path(root), read_only=True), more, page=page
        )
        raw = bounded(compact(result, more.snapshot))
        resumed = json.loads(raw)
        for file_id, kind, name, change, *_ in resumed["symbols"]:
            if kind in ("function", "method"):
                assert name not in actual and change == "moved"
                actual[name] = (resumed["files"][file_id][0], change)
        print(
            "mixed resumed",
            len(actual),
            estimate_tokens(raw),
            estimate_tokens("--page " + page + " --compact"),
        )
    assert actual == labels and shown == lines


def main() -> None:
    os.environ.update(GIT_ALLOW_PROTOCOL="file", SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
    print(
        "sha labels expected rows matched_lines git_lines shown_lines paths known hints compact "
        "normal local"
    )
    with tempfile.TemporaryDirectory() as tmp:
        mixed(Path(tmp) / "mixed")
        root = Path(tmp) / "repo"
        git(Path.cwd(), "clone", "-q", "--no-checkout", str(Path.cwd()), str(root))
        for sha, case in CASES.items():
            git(root, "-c", "core.hooksPath=/dev/null", "checkout", "-q", "--detach", sha)
            os.environ["SYNAPSE_DATA_DIR"] = str(Path(tmp) / sha)
            index_workspace(root)
            details = Details(python_sources={})
            result = impact(
                root, case.base, SymbolIndex(db_file_path(root), read_only=True), details
            )
            score(root, sha, bounded(compact(result, details.snapshot)), details, case)


if __name__ == "__main__":
    main()
