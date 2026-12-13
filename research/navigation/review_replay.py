"""Replay twelve Python reviews, one holdout and a larger patch. See DIFF42.md."""

import argparse
import ast
import json
import os
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter
from typing import Any

from research.navigation.change_impact import Details, compact, follow_up, impact, review
from synapse.core.index import SymbolIndex, is_test_path
from synapse.core.indexing import index_workspace
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET, estimate_tokens
from synapse.core.workspace import db_file_path

# Production functions and methods independently labeled from each first-parent patch.
SYNAPSE = {
    "8e0e516": dict(added="_work_slot", signature="run_watch_foreground"),
    "a66cd2b": dict(added="_open_connection", body="create_connection"),
    "92edf38": dict(added="main", body="start_detached_watch"),
    "07ad4e9": dict(added="touch_cache_file", body="record_workspace_use try_branch_switch"),
    "c0590cf": dict(
        signature="retry_windows_sharing_violation", body="collect_cache read_watch_status"
    ),
    "683ce0b": dict(added="_limit_incoming", body="_build_selected _pop_caller_group"),
}
# Separate comparison for the co-edit ranking experiment in DIFF38.md.
HOLDOUT = {
    "c78710e": dict(
        added="_workspace_state _await_watch_start",
        signature="_prepare_workspace",
        body=(
            "workspace_status_payload navigation_repair_reason ensure_workspace "
            "ensure_watch_daemon read_watch_status"
        ),
    )
}
PONYTAIL = {
    "8b50c44": dict(deleted="_normalize_config_mode", body="build_injected_context"),
    "4b7c7b9": dict(body="_pre_llm_call"),
    "09c434a": dict(body="score_todo"),
    "9b1abe9": dict(body="selftest aggregate"),
}
OHMYZSH = {
    "cb64103": dict(body="parse"),
    "e7a67d2": dict(
        added=(
            "dir_path parse_arguments Alias.to_dict Collision.is_new_collision Collision.from_dict "
            "Collision.to_dict find_aliases_in_file load_known_collisions find_all_aliases "
            "check_for_duplicates print_collisions check_for_new_collisions main"
        )
    ),
}

Pair = tuple[str, str, str]  # target leaf, path, test


def direct_calls(root: Path, names: set[str]) -> set[Pair]:
    pairs = set()
    for path in root.rglob("*.py"):
        relative = path.relative_to(root)
        if "tests" not in relative.parts or path.is_symlink():
            continue
        for test in ast.parse(path.read_bytes()).body:
            if not isinstance(test, ast.FunctionDef) or not test.name.startswith("test_"):
                continue
            for node in ast.walk(test):
                if isinstance(node, ast.Call):
                    leaf = ast.unparse(node.func).split(".")[-1]
                    if leaf in names:
                        pairs.add((leaf, relative.as_posix(), test.name))
    return pairs


def measure(report: dict[str, Any]) -> tuple[int, ...]:
    started = perf_counter()
    raw = compact(report)
    projection_us = round((perf_counter() - started) * 1_000_000)
    projected = json.loads(raw)
    assert estimate_tokens(raw) <= INSPECT_DEFAULT_TOKEN_BUDGET
    # Compare every returned site and label to the same snapshot, including longer paths.
    originals = {file["after"] or file["before"]: file for file in report["files"]}
    names = [
        row[0] if isinstance(row[0], str) else row[0][1] or row[0][0] for row in projected["files"]
    ]
    matched = []
    for i, *row in projected["symbols"]:
        original = next(
            s
            for s in originals[names[i]]["symbols"]
            if row == [s.get(k) for k in ("kind", "name", "change", "old_line", "line", "h")]
        )
        matched.append(original)
    assert len(matched) == sum(len(f.get("symbols", [])) for f in report["files"])
    assert len(names) == len(originals)
    assert len(projected["walks"]) == sum("tests" in s for s in matched)
    for target, visited, limits, direct, hints, longer in projected["walks"]:
        tests = matched[target]["tests"]
        assert (visited, limits) == (tests["visited"], tests["limits"])
        paths = [candidate["via"] for candidate in tests["candidates"]]
        for group, expected, omitted, previous in (
            ("direct", [p for p in paths if len(p) == 1], direct, tests["direct_omitted"]),
            (
                "unverified",
                [[site] for site in tests["unverified"]],
                hints,
                tests["unverified_omitted"],
            ),
            (
                "indirect",
                [p for p in paths if len(p) > 1],
                longer,
                tests["omitted"] - tests["direct_omitted"],
            ),
        ):
            actual = [
                [
                    [caller, line, report["groups"].index(projected["groups"][key])]
                    for caller, line, key in sites
                ]
                for index, sites in projected[group]
                if index == target
            ]
            remaining = iter(expected)
            assert all(path in remaining for path in actual)
            assert len(actual) + omitted == len(expected) + previous
            if group != "indirect":
                assert omitted == previous
    return (
        estimate_tokens(raw),
        len(matched),
        len(projected["direct"]),
        len(projected["unverified"]),
        len(projected["indirect"]),
        projection_us,
    )


def bounded(result: str) -> str:
    assert estimate_tokens(result) <= INSPECT_DEFAULT_TOKEN_BUDGET
    return result


def follow_cost(
    root: Path, base: str, report: dict[str, Any], old_tokens: int, details: Details, limit: int
) -> tuple[int, ...]:
    """Keep the original single-row metrics and compare the selected production changes."""

    first = bounded(compact(report, details.snapshot))
    projected = json.loads(first)
    gaps = {row[0]: row[5] for row in projected["walks"]}
    targets = sorted(
        (
            i
            for i, row in enumerate(projected["symbols"])
            if row[1] in ("function", "method")
            and row[3] not in ("ambiguous", "moved")
            and not is_test_path(_path(projected, row[0]))
        ),
        key=lambda i: -gaps.get(i, 0),
    )[:limit]
    target = targets[0]
    row = projected["symbols"][target]
    path = _path(projected, row[0])
    detail = bounded(follow_up(first, details, details.snapshot, target))
    answer = json.loads(detail)
    assert answer["symbol"] == target and answer["snapshot"] == projected["snapshot"]
    lines = 0
    for side, excerpt in answer["source"].items():
        text = (
            subprocess.check_output(["git", "show", f"{base}:{path}"], cwd=root)
            if side == "before"
            else (root / path).read_bytes()
        )
        pos = excerpt["start"] - 1
        count = len(excerpt["lines"])
        assert count and text.splitlines()[pos : pos + count] == [
            s.encode() for s in excerpt["lines"]
        ]
        lines += count
    found = [[answer["sites"][i] for i in path_ids] for path_ids in answer["indirect"]]
    assert {i for ids in answer["indirect"] for i in ids} == set(range(len(answer["sites"])))
    assert len(found) + (answer["indirect_omitted"] or 0) == gaps.get(target, 0)
    assert all(len(w) > 1 and all(site[3] in ("exact", "scoped") for site in w) for w in found)
    file = next(f for f in report["files"] if (f["after"] or f["before"]) == path)
    original = next(s for s in file["symbols"] if [s["kind"], s["name"]] == row[1:3])
    previous = [
        [[name, line, *report["groups"][group]] for name, line, group in hit["via"]]
        for hit in original.get("tests", {}).get("candidates", [])
        if len(hit["via"]) > 1
    ]
    shown = [
        [[name, line, *projected["groups"][group]] for name, line, group in sites]
        for i, sites in projected["indirect"]
        if i == target
    ]
    assert all(w in previous and w not in found for w in shown)
    assert len({json.dumps(w) for w in found}) == len(found)
    assert all(w in shown or w in found for w in previous)
    old = compact(report)
    old_first = json.loads(old)
    assert old_first["symbols"] == projected["symbols"]
    assert (
        old_first["direct"] == projected["direct"]
        and old_first["unverified"] == projected["unverified"]
    )
    old_visible = sum(i == target for i, _ in old_first["indirect"])
    extra = int(any(w[0] == target and w[5] for w in old_first["walks"]))
    return (
        *batch_cost(root, base, first, details, targets, detail),
        target,
        2 + extra,
        estimate_tokens(old) + _patch_cost(root, base, path) + extra * old_tokens,
        len(previous) - old_visible,
        estimate_tokens(first),
        len(projected["indirect"]),
        estimate_tokens(detail),
        lines,
        sum(side["omitted"] for side in answer["source"].values()),
        len(found),
        answer["indirect_omitted"] or 0,
    )


def _patch_cost(root: Path, base: str, path: str) -> int:
    patch = subprocess.check_output(
        ["git", "diff", "--no-ext-diff", "--no-textconv", "-U0", base, "--", path],
        cwd=root,
        text=True,
    )
    return estimate_tokens(patch)


def batch_cost(
    root: Path, base: str, first: str, details: Details, targets: list[int], detail: str
) -> tuple[int, ...]:
    """Compare single rows plus per-file patches with a batch including retries."""
    projected = json.loads(first)
    target = targets[0]
    singles = {target: detail}
    for i in targets[1:]:
        singles[i] = bounded(follow_up(first, details, details.snapshot, i))
    patches: dict[str, int] = {}
    totals = {}
    tail_selectors = []
    wanted = {}
    for i, raw in singles.items():
        single = json.loads(raw)
        assert not single["indirect_omitted"]
        wanted[i] = [[single["sites"][j] for j in ids] for ids in single["indirect"]]
        file_id, kind, name, *_ = projected["symbols"][i]
        filename = _path(projected, file_id)
        for side, source in single["source"].items():
            totals[i, side] = len(source["lines"]) + source["omitted"]
            if source["omitted"]:
                if i == target:
                    changed = details.sources[filename, kind, name][side][1]
                    tail_selectors.append(f"{i}:{side}:{changed[len(source['lines'])]}")
                if filename not in patches:
                    patches[filename] = _patch_cost(root, base, filename)
    baseline = (
        estimate_tokens(first) + sum(map(estimate_tokens, singles.values())) + sum(patches.values())
    )
    cost = estimate_tokens(first)
    calls = 1
    seen: dict[tuple[int, str, int], str] = {}
    selectors = list(map(str, targets))
    retries = 0
    remaining_paths = 0
    groups = list(projected["groups"])
    sites: list[list[Any]] = []
    for tier in ("direct", "indirect"):
        for _, witness in projected[tier]:
            for site in witness:
                if site not in sites:
                    sites.append(site)
    received = dict.fromkeys(targets, 0)
    cursor = None
    cursor_tokens = 0
    while selectors or cursor:
        path_page = not selectors
        if path_page:
            assert cursor and retries <= sum(map(len, wanted.values()))
            selectors = [cursor]
            retries += 1
            cursor_tokens += estimate_tokens(cursor)
        raw = bounded(review(first, details, details.snapshot, selectors))
        calls += 1
        cost += estimate_tokens(raw)
        batch = json.loads(raw)
        assert batch["snapshot"] == projected["snapshot"]
        selectors = []
        assert not batch.get("path_gap")
        if "site_start" in batch:
            assert batch["site_start"] == len(sites) and batch["group_start"] == len(groups)
            for group in batch["groups"]:
                assert group not in groups
                groups.append(group)
            for site in batch["sites"]:
                assert site not in sites and 0 <= site[2] < len(groups)
                sites.append(site)
        if path_page:
            assert any(row["indirect"] for row in batch["rows"])
        if any("indirect" in r for r in batch["rows"]):
            cursor = batch.get("next_paths")
            assert bool(cursor) == any(r.get("indirect_omitted") for r in batch["rows"])
        for result in batch["rows"]:
            i = result["symbol"]
            if "indirect" in result:
                for ids in result["indirect"]:
                    assert all(0 <= j < len(sites) for j in ids)
                    path = [[sites[j][0], sites[j][1], *groups[sites[j][2]]] for j in ids]
                    assert path == wanted[i][received[i]]
                    received[i] += 1
                omitted = result["indirect_omitted"] or 0
                assert received[i] + omitted == len(wanted[i])
                if not path_page:
                    remaining_paths += omitted
            if path_page:
                assert "source" not in result
                continue
            filename = projected["files"][projected["symbols"][i][0]][0]
            for side, page in result["source"].items():
                name = filename if isinstance(filename, str) else filename[int(side == "after")]
                blob = (
                    subprocess.check_output(["git", "cat-file", "blob", f"{base}:{name}"], cwd=root)
                    if side == "before"
                    else (root / name).read_bytes()
                )
                original_lines = blob.splitlines(keepends=True)
                assert page["lines"] and "gap" not in page
                assert len(page["lines"]) + page["skipped"] + page["remaining"] == totals[i, side]
                file_id, kind, name, *_ = projected["symbols"][i]
                changed = details.sources[_path(projected, file_id), kind, name][side][1]
                pos = page["skipped"]
                assert [n for n, _ in page["lines"]] == list(
                    changed[pos : pos + len(page["lines"])]
                )
                for number, content in page["lines"]:
                    assert original_lines[number - 1] == content.encode()
                    assert (i, side, number) not in seen
                    seen[i, side, number] = content
                if page["remaining"]:
                    selectors.append(f"{i}:{side}:{page['next']}")
    assert received == {i: len(paths) for i, paths in wanted.items()}
    assert len(seen) == sum(totals.values())
    # Separately probe the first missing line of each side given known coordinates.
    tail_tokens = tail_lines = 0
    if tail_selectors:
        tail = bounded(review(first, details, details.snapshot, tail_selectors))
        tail_tokens = estimate_tokens(tail)
        for result in json.loads(tail)["rows"]:
            for side, page in result["source"].items():
                assert not page["remaining"]
                assert all(seen[target, side, n] == text for n, text in page["lines"])
                tail_lines += len(page["lines"])
        assert tail_lines == sum(s["omitted"] for s in json.loads(detail)["source"].values())
    return (
        tail_tokens,
        tail_lines,
        len(targets),
        1 + len(singles) + len(patches),
        baseline,
        calls,
        cost,
        retries,
        remaining_paths,
        cursor_tokens,
        len(seen),
        sum(map(len, wanted.values())),
    )


def _path(first: dict[str, Any], file: int) -> str:
    paths = first["files"][file][0]
    return paths if isinstance(paths, str) else str(paths[1] or paths[0])


def replay(root: Path, sha: str, labels: dict[str, str], limit: int = 2) -> None:
    subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "checkout", "-q", "--detach", sha],
        cwd=root,
        check=True,
    )
    base = "d5abebe" if sha == "a1e2318" else "HEAD^"
    patch = subprocess.check_output(
        ["git", "diff", "--no-ext-diff", "--no-textconv", base], cwd=root, text=True
    )
    expected = {(name, label) for label, names in labels.items() for name in names.split()}
    pairs = direct_calls(root, {name.split(".")[-1] for name, _ in expected}) if labels else set()
    # All same-name main calls here import synapse.cli.main, outside the watch entrypoint.
    controls = {pair for pair in pairs if sha == "92edf38" and pair[0] == "main"}
    if sha == "92edf38":
        assert len(controls) == 84 and all(path.startswith("tests/cli/") for _, path, _ in controls)
    pairs -= controls
    start = perf_counter()
    details = Details()
    with tempfile.TemporaryDirectory() as store:
        os.environ.update(SYNAPSE_DATA_DIR=store, SYNAPSE_NO_IGNORE_BOOTSTRAP="1")
        index_workspace(root)
        result = impact(root, base, SymbolIndex(db_file_path(root), read_only=True), details)
    elapsed = perf_counter() - start
    raw = json.dumps(result, separators=(",", ":"))
    report = json.loads(raw)
    metrics = (
        *measure(report),
        *follow_cost(root, base, report, estimate_tokens(raw), details, limit),
    )
    if not labels:
        print(
            sha,
            *(["-"] * 13),
            estimate_tokens(raw),
            estimate_tokens(patch),
            *metrics,
            round(elapsed, 2),
        )
        return
    actual = set()
    direct: set[Pair] = set()
    hints: set[Pair] = set()
    indirect = omitted = hidden_hints = limited = 0
    for file in report["files"]:
        path = Path(file["after"] or file["before"])
        if path.suffix != ".py" or "tests" in path.parts:
            continue
        for symbol in file.get("symbols", []):
            if symbol["kind"] not in ("function", "method"):
                continue
            actual.add((symbol["name"], symbol["change"]))
            name = symbol["name"].split(".")[-1]
            if tests := symbol.get("tests"):
                limited += bool(tests["limits"])
                omitted += tests["omitted"]
                hidden_hints += tests["unverified_omitted"]
                for hit in tests["candidates"]:
                    if len(hit["via"]) == 1:
                        test, _, group = hit["via"][0]
                        direct.add((name, report["groups"][group][0], test))
                    else:
                        indirect += 1
                for test, _, group in tests["unverified"]:
                    hints.add((name, report["groups"][group][0], test))
    assert direct.isdisjoint(hints), "A call appeared in both evidence groups"
    print(
        sha,
        len(actual & expected),
        len(expected),
        len(actual - expected),
        len(pairs),
        len(direct & pairs),
        len(hints & pairs),
        len((direct | hints) - pairs),
        len(controls),
        len((direct | hints) & controls),
        indirect,
        omitted,
        hidden_hints,
        limited,
        estimate_tokens(raw),
        estimate_tokens(patch),
        *metrics,
        round(elapsed, 2),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ponytail", type=Path)
    parser.add_argument("ohmyzsh", type=Path)
    parser.add_argument("--wide", action="store_true", help="Only the large patch, up to four rows")
    args = parser.parse_args()
    os.environ["GIT_ALLOW_PROTOCOL"] = "file"
    print(
        "sha correct expected extra known direct hints outside controls hits indirect "
        "omitted hidden_hints limited tokens patch compact symbols "
        "direct_all hints_all indirect_all projection_us "
        "tail_tokens tail_lines "
        "rows baseline_calls baseline batch_calls batch path_retries short_paths "
        "cursor_tokens all_lines all_paths "
        "target old_calls old_total old_new_paths first first_indirect follow lines more_lines "
        "new_paths remaining seconds"
    )
    histories = [
        (Path.cwd(), SYNAPSE),
        (args.ponytail, PONYTAIL),
        (args.ohmyzsh, OHMYZSH),
        (Path.cwd(), {**HOLDOUT, "a1e2318": {}}),
    ]
    if args.wide:
        histories = [(Path.cwd(), {"a1e2318": {}})]
    for repo, cases in histories:
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp) / "repo"
            subprocess.run(
                ["git", "clone", "-q", "--no-checkout", str(repo.resolve()), str(checkout)],
                check=True,
            )
            for commit, changes in cases.items():
                replay(checkout, commit, changes, limit=4 if args.wide else 2)
