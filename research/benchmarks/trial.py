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
    "py_maint": (
        "Trace ensure_watch_daemon to request_watch_stop when a relation index is "
        "missing. Compare a busy watch lock where maintenance clears after reading "
        "status with two busy iterations where maintenance persists and the same "
        "running live PID remains. Assume no timeout, no prior requests and a "
        "successful first stop request. How many stop requests are issued, and with "
        "what argument?"
    ),
    "py_list": (
        "Trace write_entry to _ensure_mapping in cli/config_codecs.py for a list-shaped "
        'target with key path ("a", "b") and empty data. What path reaches the mapping '
        "helper, where does the entry land, and what if b already contains {}?"
    ),
    "ts_fuzzy": (
        "Trace doScoreItemFuzzy to doScoreItemFuzzySingle in common/fuzzyScorer.ts with "
        "no full path identity match and two query pieces. What if the first piece "
        "yields NO_MATCH? How many pieces are scored, and what returns?"
    ),
    "ts_icon": (
        "Trace triggerClickAnimation to createOverlay in "
        "browser/ui/animations/animations.ts for FloatingIcons. Compare calls with and "
        "without an icon. What vertical bounce and duration apply?"
    ),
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
    "py_legacy": (
        "Trace synapse_add_ignored_directories to _adopt_ignore_file. A valid project "
        "config has just one normalized legacy directory 'vendor/gen'. We request "
        "'/vendor/gen/'. Compare a missing .synapseignore with an existing empty one. "
        "Is the rule added or already present, and when is the legacy key removed?"
    ),
    "py_marker": (
        "Does a true has_managed_instruction_block mean find_heading_block ran and "
        "found a span? Compare a lone legacy begin marker plus a valid managed heading "
        "with no legacy markers and just one managed heading followed by body text "
        "and a new '### Notes' line. Explain the span lookup outcome and boolean in each."
    ),
    "py_owner": (
        "Trace ensure_watch_daemon to request_watch_stop for a missing relation index. "
        "With handoff acquired and maintenance still needed, the watch lock is busy. "
        "When is a stop requested for a live owner A? What if the stop helper reads "
        "owner B instead? Can the next busy iteration request a stop for B?"
    ),
    "ts_rename": (
        "Trace the node/pfs.ts rename function to isRootOrDriveLetter. Atomic rename "
        "fails for 'A' to 'a' with EXDEV, or for 'A.' to 'a.' with EACCES. "
        "Which error propagates and which case attempts cleanup if copying succeeds? "
        "Give the cleanup argument and mode, and what happens if the guard returns true."
    ),
    "ts_top": (
        "Trace common/arrays.ts top to findFirstIdxMonotonousOrArrLen. Sort by numeric "
        "key ascending, ignoring letter tags. For [2a, 4b, 4c, 2d] with n=2, which "
        "later items trigger the search, what index does it return, and what is the "
        "final tagged order? What changes for n=0?"
    ),
    "ts_media": (
        "Trace isMediaSourceAllowed to isUNC. With no custom schemes and a callback "
        "that always denies, compare a relative source under a file base with a "
        "nonempty authority and an absolute local file mapped to vscodeRemote. "
        "For the mapping, compare identical path/query/fragment with a changed "
        "fragment only. Which inputs pass and when does the callback run?"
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
