"""Replay twelve Python reviews and one holdout. See REVIEW37.md and DIFF38.md."""

import argparse
import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from synapse.core.navigation import estimate_tokens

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


def replay(root: Path, sha: str, labels: dict[str, str]) -> None:
    subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "checkout", "-q", "--detach", sha],
        cwd=root,
        check=True,
    )
    patch = subprocess.check_output(
        ["git", "diff", "--no-ext-diff", "--no-textconv", "HEAD^"], cwd=root, text=True
    )
    expected = {(name, label) for label, names in labels.items() for name in names.split()}
    pairs = direct_calls(root, {name.split(".")[-1] for name, _ in expected})
    # All same-name main calls here import synapse.cli.main, outside the watch entrypoint.
    controls = {pair for pair in pairs if sha == "92edf38" and pair[0] == "main"}
    if sha == "92edf38":
        assert len(controls) == 84 and all(path.startswith("tests/cli/") for _, path, _ in controls)
    pairs -= controls
    raw = subprocess.check_output(
        [sys.executable, "-m", "research.navigation.change_impact", str(root), "--base", "HEAD^"],
        text=True,
    ).strip()
    report = json.loads(raw)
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
        "omitted hidden_hints limited tokens patch"
    )
    for repo, cases in (
        (Path.cwd(), SYNAPSE),
        (args.ponytail, PONYTAIL),
        (args.ohmyzsh, OHMYZSH),
        (Path.cwd(), HOLDOUT),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp) / "repo"
            subprocess.run(
                ["git", "clone", "-q", "--no-checkout", str(repo.resolve()), str(checkout)],
                check=True,
            )
            for commit, changes in cases.items():
                replay(checkout, commit, changes)
