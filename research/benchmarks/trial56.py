"""Prepare historical Claude Code sessions offline and score a sealed batch."""

import argparse
import difflib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from secrets import SystemRandom, token_hex
from typing import Any

from tree_sitter_language_pack import cache_dir, downloaded_languages

from research.benchmarks import trial57
from research.benchmarks.trial import TASKS, wire

CORPUS = "b6ee279f67000b1fe3f0877a62b11262b06eb223"
ARMS = {
    "none": None,
    "0.7.0": "36e710a461457b417eba89f9caed161dd9cc078f",
    "rc2": "c0590cf97d0cd6e011dad0a437bbc15afb47332e",
    "rc3": "7f230a3f5372bf9a259c657580b1d9ff0b2544f4",
}
QUESTIONS = {
    "py_legacy": TASKS["py_legacy"],
    "py_owner": TASKS["py_owner"],
    "py_marker": TASKS["py_marker"],
    "py_list": TASKS["py_list"] + " Edit only _ensure_list so an invalid list reports "
    "the full dotted key path rather than just its final component. Preserve other behavior.",
}
EDIT = "src/synapse/cli/config_codecs.py"
GUIDE = (
    "Use only this workspace. Cite both invocation sites by relative file and line. "
    "Explain behavior from source. Make no changes unless explicitly asked. "
    "Omit tool names, environment and session details from your answer.\n"
)
MCP = {"mcp__synapse__synapse_orient", "mcp__synapse__synapse_inspect"}
Row = dict[str, Any]


def export(revision: str, dest: Path, pattern: str) -> None:
    data = subprocess.check_output(["git", "archive", revision, pattern])
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(dest, filter="data")


def configuration(case: Path, runtime: Path | None, grammar: str) -> Row:
    if runtime is None:
        return {"mcpServers": {}}
    home = case / "home"
    cache = Path(cache_dir())
    private = home / cache.relative_to(Path.home())
    private.mkdir(parents=True)
    shutil.copy(cache.parent / "manifest.json", private.parent)
    for binary in cache.glob(f"libtree_sitter_{grammar}*"):
        shutil.copy(binary, private)
    server = {
        "command": sys.executable,
        "args": ["-P", str(Path(__file__).with_name("trial56_mcp.py").resolve())],
        "env": {
            "HOME": str(home),
            "PYTHONPATH": str(runtime / "src"),
            "SYNAPSE_DATA_DIR": str(case / "data"),
            "SYNAPSE_NO_IGNORE_BOOTSTRAP": "1",
            "SYNAPSE_SHARED_WATCH": "0",
        },
    }
    return {"mcpServers": {"synapse": server}}


def questions(batch: Path) -> dict[str, str]:
    return QUESTIONS | trial57.QUESTIONS if (batch / "external").is_dir() else QUESTIONS


def frozen_tree(batch: Path, task: str) -> Path:
    return batch / "external" / task if task in trial57.SOURCES else batch / "frozen"


def prepare(batch: Path, model: str, usd: float, inputs: Path | None = None) -> None:
    required = {"python"}
    if inputs is not None:
        required.update(source[2] for source in trial57.SOURCES.values())
    missing = required - {"csharp"} - set(downloaded_languages())  # C# ships as a wheel.
    if missing:
        raise ValueError(f"Missing local grammars: {sorted(missing)}")
    batch.mkdir(mode=0o700, parents=True)
    if inputs is not None:
        trial57.freeze(inputs.resolve(), batch / "external")
    export(CORPUS, batch / "frozen", "src/**/*.py")
    for arm, revision in ARMS.items():
        if revision:
            export(revision, batch / arm, "src")
    jobs = []
    for task, question in questions(batch).items():
        grammar = trial57.SOURCES[task][2] if task in trial57.SOURCES else "python"
        for arm, revision in ARMS.items():
            case = batch / token_hex(12)
            root = case / "workspace"
            shutil.copytree(frozen_tree(batch, task), root)
            (case / "home").mkdir()
            config = configuration(case, batch / arm if revision else None, grammar)
            files = ["Read", "Glob", "Grep"]
            if task == "py_list":
                files.append("Edit")
            allowed = files + (sorted(MCP) if revision else [])
            argv = [
                "claude",
                "--bare",
                "--restricted",
                "--strict-mcp-config",
                "--disable-slash-commands",
                "--no-session-persistence",
                "--mcp-config",
                wire(config),
                "--tools",
                ",".join(files),
                "--allowedTools",
                ",".join(allowed),
                "--permission-mode",
                "dontAsk",
                "--model",
                model,
                "--max-budget-usd",
                str(usd),
                "--verbose",
                "--output-format",
                "stream-json",
                "--print",
                GUIDE + question,
            ]
            jobs.append(
                {
                    "arm": arm,
                    "task": task,
                    "model": model,
                    "argv": argv,
                    "cwd": str(root),
                    "env": {
                        "HOME": str(case / "home"),
                        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                    },
                    "log": str(case / "events.jsonl"),
                }
            )
    SystemRandom().shuffle(jobs)
    save(batch / "plan.jsonl", jobs)


def save(path: Path, rows: list[Row]) -> None:
    with path.open("x", encoding="utf-8") as stream:
        for row in rows:
            print(wire(row), file=stream)


def load(path: Path) -> list[Row]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def verified_diff(root: Path, task: str) -> str:
    frozen = frozen_tree(root.parents[1], task)
    pending = [Path(".")]
    diff = ""
    while pending:
        path = pending.pop()
        before, after = frozen / path, root / path
        if after.is_symlink():
            raise ValueError("Symlink in trial workspace")
        if before.is_dir():
            names = {p.name for p in before.iterdir()}
            if not after.is_dir() or names != {p.name for p in after.iterdir()}:
                raise ValueError("Trial workspace contents changed")
            pending.extend(path / name for name in names)
            continue
        state = after.stat()
        if state.st_mode != before.stat().st_mode or state.st_nlink != 1:
            raise ValueError("Invalid trial file")
        original, current = before.read_bytes(), after.read_bytes()
        if original != current:
            if task != "py_list" or path.as_posix() != EDIT:
                raise ValueError("Unexpected change outside requested edit")
            old = original.decode().splitlines(True)
            new = current.decode().splitlines(True)
            diff = "".join(difflib.unified_diff(old, new, EDIT, EDIT))
    return diff


FAILURES = {
    "error_during_execution",
    "error_max_turns",
    "error_max_budget_usd",
    "error_max_structured_output_retries",
}


def capture(job: Row) -> tuple[Row | None, Row]:
    events = load(Path(job["log"]))
    (init,) = [e for e in events if e.get("subtype") == "init"]
    (result,) = [e for e in events if e["type"] == "result"]
    status = result["subtype"]
    failed = status in FAILURES
    if (
        result != events[-1]
        or (not failed and status != "success")
        or result["is_error"] is not failed
    ):
        raise ValueError("Incomplete session")
    enabled = job["arm"] != "none"
    models = result["modelUsage"]
    if (
        init["model"] != job["model"]
        or not isinstance(models, dict)
        or (set(models) != {job["model"]} and not (failed and not models))
    ):
        raise ValueError("Unexpected model")
    tools = set(init["tools"])
    expected = {"Read", "Grep", "Glob"}
    if job["task"] == "py_list":
        expected.add("Edit")
    if tools != (expected | MCP if enabled else expected):
        raise ValueError("Unexpected tool profile")
    messages = [e["message"] for e in events if e["type"] == "assistant"]
    calls = [b["name"] for m in messages for b in m["content"] if b["type"] == "tool_use"]
    if (not messages and not failed) or not set(calls) <= tools:
        raise ValueError("Undeclared tool")
    usage = result["usage"]
    metrics = {
        k: usage[k]
        for k in (
            "input_tokens",
            "cache_read_input_tokens",
            "cache_creation_input_tokens",
            "output_tokens",
        )
    }
    if any(type(n) is not int or n < 0 for n in (*metrics.values(), result["duration_ms"])):
        raise ValueError("Malformed usage")
    if not models and (messages or sum(metrics.values())):
        raise ValueError("Missing model attribution")
    metrics.update(
        total_tokens=sum(metrics.values()),
        requests=len({m["id"] for m in messages}),
        calls=len(calls),
        navigation=sum(c in MCP for c in calls),
        manual_reads=calls.count("Read"),
        duration_ms=result["duration_ms"],
    )
    task = job["task"]
    diff = verified_diff(Path(job["cwd"]), task)
    if task == "py_list":
        metrics["wrote"] = int(bool(diff))
    if failed:
        return None, {**metrics, "status": status}
    answer = result["result"]
    packet = {"question": (QUESTIONS | trial57.QUESTIONS)[task], "answer": answer}
    if task == "py_list":
        packet["diff"] = diff
    if not answer.strip() or re.search(
        r"mcp__|synapse_(orient|inspect)|\brc[23]\b|0\.[78]\.0|/(users|home|tmp)/|[a-f0-9]{24}",
        wire(packet),
        re.I,
    ):
        raise ValueError("Missing or potentially identifying answer")
    return packet, {**metrics, "status": status}


def blind(batch: Path) -> None:
    packets, records = [], []
    jobs = load(batch / "plan.jsonl")
    pairs = {(arm, task) for arm in ARMS for task in questions(batch)}
    if len(jobs) != len(pairs) or {(j["arm"], j["task"]) for j in jobs} != pairs:
        raise ValueError("Expected one session per arm and task")
    for job in jobs:
        packet, metrics = capture(job)
        alias = token_hex(12)
        if packet is not None:
            packets.append({"id": alias, **packet})
        records.append({"id": alias, "arm": job["arm"], "task": job["task"], **metrics})
    SystemRandom().shuffle(packets)
    save(batch / "private.jsonl", records)
    save(batch / "judge.jsonl", packets)


def join(batch: Path) -> list[Row]:
    records = load(batch / "private.jsonl")
    scores = load(batch / "scores.jsonl")
    by_id = {row["id"]: row["score"] for row in scores}
    expected = {r["id"] for r in records if r["status"] == "success"}
    if (
        any(r["status"] not in FAILURES | {"success"} for r in records)
        or len({r["id"] for r in records}) != len(records)
        or len(records) != len(ARMS) * len(questions(batch))
        or len(by_id) != len(scores)
        or by_id.keys() != expected
        or any(type(s) is not int or s not in range(4) for s in by_id.values())
    ):
        raise ValueError("Expected one integer score from 0 to 3 per anonymous answer")
    return [dict(row, accuracy=by_id.get(row["id"], 0)) for row in records]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("prepare", "blind", "join"))
    parser.add_argument("batch", type=Path)
    parser.add_argument(
        "--inputs", type=Path, help="Include pinned cycle 57 sources during prepare"
    )
    parser.add_argument("--model")
    parser.add_argument("--usd", type=float)
    args = parser.parse_args()
    batch = args.batch.resolve()
    if args.step == "prepare":
        if not args.model or not args.usd or not 0 < args.usd < float("inf"):
            parser.error("Provide an exact Sonnet 5 model ID and positive per-session USD cap")
        prepare(batch, args.model, args.usd, args.inputs)
    elif args.step == "blind":
        blind(batch)
    else:
        for row in join(batch):
            print(wire(row))


if __name__ == "__main__":
    main()
