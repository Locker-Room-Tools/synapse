"""Replay twelve Python reviews, one holdout and a larger patch. See DIFF40.md."""

import argparse
import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter
from typing import Any

from research.navigation.change_impact import compact
from synapse.core.index import is_test_path
from synapse.core.navigation import INSPECT_DEFAULT_TOKEN_BUDGET, estimate_tokens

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


def follow_cost(root: Path, base: str, report: dict[str, Any], old_tokens: int) -> tuple[int, ...]:
    """One production change per review, preferring the largest known indirect gap."""

    def run(*options: str) -> str:
        result = subprocess.check_output(
            [
                sys.executable,
                "-m",
                "research.navigation.change_impact",
                str(root),
                "--base",
                base,
                *options,
            ],
            text=True,
        ).strip()
        assert estimate_tokens(result) <= INSPECT_DEFAULT_TOKEN_BUDGET
        return result

    start = perf_counter()
    first = run("--compact")
    projected = json.loads(first)
    gaps = {row[0]: row[5] for row in projected["walks"]}
    target = max(
        (
            i
            for i, row in enumerate(projected["symbols"])
            if row[1] in ("function", "method")
            and row[3] not in ("ambiguous", "moved")
            and not is_test_path(_path(projected, row[0]))
        ),
        key=lambda i: gaps.get(i, 0),
    )
    row = projected["symbols"][target]
    path = _path(projected, row[0])
    detail = run("--follow", projected["snapshot"], str(target))
    elapsed = round(1000 * (perf_counter() - start))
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
    patch = subprocess.check_output(
        ["git", "diff", "--no-ext-diff", "--no-textconv", "-U0", base, "--", path],
        cwd=root,
        text=True,
    )
    return (
        target,
        2 + extra,
        estimate_tokens(old) + estimate_tokens(patch) + extra * old_tokens,
        len(previous) - old_visible,
        estimate_tokens(first),
        len(projected["indirect"]),
        estimate_tokens(detail),
        lines,
        sum(side["omitted"] for side in answer["source"].values()),
        len(found),
        answer["indirect_omitted"] or 0,
        elapsed,
    )


def _path(first: dict[str, Any], file: int) -> str:
    paths = first["files"][file][0]
    return paths if isinstance(paths, str) else str(paths[1] or paths[0])


def replay(root: Path, sha: str, labels: dict[str, str]) -> None:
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
    raw = subprocess.check_output(
        [sys.executable, "-m", "research.navigation.change_impact", str(root), "--base", base],
        text=True,
    ).strip()
    elapsed = perf_counter() - start
    report = json.loads(raw)
    metrics = (*measure(report), *follow_cost(root, base, report, estimate_tokens(raw)))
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
    args = parser.parse_args()
    os.environ["GIT_ALLOW_PROTOCOL"] = "file"
    print(
        "sha correct expected extra known direct hints outside controls hits indirect "
        "omitted hidden_hints limited tokens patch compact symbols "
        "direct_all hints_all indirect_all projection_us "
        "target old_calls old_total old_new_paths first first_indirect follow lines more_lines "
        "new_paths remaining pair_ms seconds"
    )
    for repo, cases in (
        (Path.cwd(), SYNAPSE),
        (args.ponytail, PONYTAIL),
        (args.ohmyzsh, OHMYZSH),
        (Path.cwd(), {**HOLDOUT, "a1e2318": {}}),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp) / "repo"
            subprocess.run(
                ["git", "clone", "-q", "--no-checkout", str(repo.resolve()), str(checkout)],
                check=True,
            )
            for commit, changes in cases.items():
                replay(checkout, commit, changes)
