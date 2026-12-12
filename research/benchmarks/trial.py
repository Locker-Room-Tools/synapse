"""Log local two-tool sessions and export anonymous answers separately from costs."""

import argparse
import json
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from time import perf_counter_ns
from typing import Any

from synapse.mcp.tools import synapse_inspect, synapse_orient

TASKS = {
    "edit": (
        "Trace removeProperty to parseTree. What signals deletion, and how is the "
        "caller's original path protected from mutation?"
    ),
    "assert": (
        "Trace softAssert to isCancellationError. When is a report made, and "
        "does onUnexpectedError forward a cancelled error to the handler?"
    ),
    "policy": (
        "Trace sanitizeSurvivingStalePolicy to onUnexpectedError. When a stale "
        "policy is being replaced and the Monaco policy factory throws, which "
        "error gets reported, which reaches the caller, and is sanitization retried?"
    ),
    "link": (
        "A reviewer says isPortableLinkTarget calls isPortableMarkdownTarget and "
        "therefore accepts '#section'. Check the direction in source and explain "
        "whether each function accepts that input."
    ),
}
GUIDE = (
    "Use only the supplied Synapse gateway for evidence. Start with orient. "
    "It accepts terms, optionally path_scope. Inspect takes symbols (handles), "
    "optionally focus, line or mode. mode=path takes ordered start and end handles "
    "for a bounded exact/scoped call route. A miss cannot establish absence. "
    "Inspect without mode returns source, callers and callees. Use a single "
    "containing symbol with line for a source window. Cite the intermediate "
    "function and both invocation locations where applicable. Distinguish "
    "structural proof (exact or scoped) from unique-name guesses and source "
    "observations. Answer concisely in English."
)


def prompt(task: str) -> str:
    return GUIDE + "\n" + TASKS[task]


def wire(value: object) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def invoke(root: Path, tool: str, args: dict[str, Any]) -> str:
    if tool == "orient" and args.keys() <= {"terms", "path_scope"}:
        return synapse_orient(workspace_path=str(root), **args)
    if tool == "inspect" and args.keys() <= {"symbols", "focus", "line", "column", "mode"}:
        return synapse_inspect(workspace_path=str(root), **args)
    raise ValueError("Invalid trial tool or argument")


def record(root: Path, log: Path, tool: str, args: dict[str, Any]) -> str:
    """One sequential writer per fresh session. Keep raw records outside Git."""
    start = perf_counter_ns()
    if tool == "answer":
        if set(args) != {"text"} or not isinstance(args["text"], str) or not args["text"].strip():
            raise ValueError("Expected a nonempty answer")
        output = "recorded"
    else:
        try:
            output = invoke(root, tool, args)
        except (ValueError, TypeError) as error:
            output = wire({"error": str(error)})
    row = {"tool": tool, "args": args, "output": output, "ns": perf_counter_ns() - start}
    with log.open("a", encoding="utf-8") as stream:
        stream.write(wire(row) + "\n")
    return output


def summarize(log: Path, task: str, count: Callable[[str], int]) -> dict[str, int]:
    rows = [json.loads(row) for row in log.read_text(encoding="utf-8").splitlines()]
    if len(rows) < 2 or rows[0]["tool"] != "orient" or rows[-1]["tool"] != "answer":
        raise ValueError("Incomplete session")
    totals = {
        "calls": 0,
        "prompt": count(prompt(task)),
        "arguments": 0,
        "responses": 0,
        "tool_ns": 0,
        "answer": count(rows[-1]["args"]["text"]),
    }
    for row in rows[:-1]:
        if row["tool"] not in ("orient", "inspect"):
            raise ValueError("Unexpected event or duplicate answer")
        totals["calls"] += 1
        totals["arguments"] += count(wire(row["args"]))
        totals["responses"] += count(row["output"])
        totals["tool_ns"] += row["ns"]
    return totals


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--path-source", action="store_true", help="Request excerpts for plain path calls"
    )
    parser.add_argument("workspace", type=Path)
    parser.add_argument("log", type=Path)
    parser.add_argument("task", choices=TASKS)
    parser.add_argument(
        "action", choices=("prompt", "orient", "inspect", "answer", "cost", "blind")
    )
    parser.add_argument("argument", nargs="?", default="")
    args = parser.parse_args()
    if args.action == "prompt":
        print(prompt(args.task))
    elif args.action == "cost":
        codec = import_module("tiktoken").get_encoding("o200k_base")
        print(wire(summarize(args.log, args.task, lambda text: len(codec.encode_ordinary(text)))))
    elif args.action == "blind":
        summarize(args.log, args.task, len)
        last = json.loads(args.log.read_text(encoding="utf-8").splitlines()[-1])
        print(wire({"question": TASKS[args.task], "answer": last["args"]["text"]}))
    else:
        data = {"text": args.argument} if args.action == "answer" else json.loads(args.argument)
        if not isinstance(data, dict):
            parser.error("Use a JSON object")
        if args.path_source and args.action == "inspect" and data.get("mode") == "path":
            data.setdefault("focus", "source")
        print(record(args.workspace.resolve(strict=True), args.log, args.action, data))


if __name__ == "__main__":
    main()
