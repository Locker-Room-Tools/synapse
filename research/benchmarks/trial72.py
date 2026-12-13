"""Measure voluntary navigation and batching with RC5 and shared sibling lists."""

import json
import sys
from contextlib import ExitStack
from pathlib import Path

from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import assign, gateway, prepare

TASKS = (
    (
        "click",
        "",
        "Trace Context.exit through cleanup. Cite the close call, its delegation and the "
        "exit stack unwind. Which exception arguments does normal close pass, what happens "
        "to the stack after successful unwinding and how does exit then terminate?",
        (("core.py", 792), ("core.py", 660), ("core.py", 674)),
    ),
    (
        "pflag@v1.0.10",
        "",
        "A change to stringArrayValue must preserve repeated flag semantics. Cite the "
        "first Set assignment, the later Set append and the Append method's update. "
        "How do Set and Append differ on a fresh value with defaults? Does Append mark it changed?",
        (("string_array.go", 18), ("string_array.go", 21), ("string_array.go", 27)),
    ),
    (
        "serilog-4.2.0",
        "",
        "Trace LogContext.PushProperty through the single-enricher Push and its cleanup. "
        "Cite the delegation, the stack update and the restoration on disposal. Which object "
        "wraps the property and what stack state does the returned token retain?",
        (
            ("src/Serilog/Context/LogContext.cs", 57),
            ("src/Serilog/Context/LogContext.cs", 76),
            ("src/Serilog/Context/LogContext.cs", 177),
        ),
    ),
    (
        "base64-0.22.1",
        "",
        "Assess a change to the deprecated engine encoding helpers. Cite the three delegations "
        "for an owned string, an existing string and a byte slice in that order. Name the "
        "three replacement Engine methods and give the slice helper's result type.",
        (("src/encode.rs", 29), ("src/encode.rs", 43), ("src/encode.rs", 56)),
    ),
    (
        "httpx",
        "",
        "Compare Response.close and Response.aclose. Cite their underlying stream shutdown "
        "calls, synchronous first. What happens on a mismatched stream type, how are duplicate "
        "closes avoided and when is the flag set relative to shutdown?",
        (("_models.py", 972), ("_models.py", 1076)),
    ),
    (
        "uuid@v1.6.0",
        "",
        "Trace the valid NullUUID text marshaler to the plain UUID's hexadecimal encoding. "
        "Cite the delegation and the encoding call. How many bytes are used for that text "
        "and what do invalid nullable text and binary marshaling each return?",
        (("null.go", 82), ("marshal.go", 12)),
    ),
    (
        "nodatime-3.2.2",
        "",
        "Compare Duration.FromTicks for long and double. Cite the long overload's tick "
        "decomposition and the double overload's final factory call. Which overload checks "
        "the argument range explicitly? How does each convert ticks to nanoseconds?",
        (("src/NodaTime/Duration.cs", 1049), ("src/NodaTime/Duration.cs", 1065)),
    ),
    (
        "dotenv",
        "",
        "Trace set_key and unset_key into the common rewrite helper. Cite the two context "
        "manager calls and the final replacement. What happens to the mode if known, and "
        "what happens to the temporary file and exception if replacement fails?",
        (("main.py", 227), ("main.py", 270), ("main.py", 184)),
    ),
)


def experiment(stack: ExitStack) -> Trial:
    server = gateway(stack)

    def arm(session: str, task: int) -> str:
        return "rc5" if assign(session, task) == "rc4" else "shared"

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        source = "rc4" if group == "rc5" else "candidate"
        return server.reply(case, source, task, "setup" if action == "show" else action, args)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=arm)


def usage(log: list[Row]) -> dict[str, int]:
    if len(log) < 3 or log[1]["action"] != "orient":
        raise ValueError("Missing first orientation")
    batches = references = shared = 0
    for row in log[1:-1]:
        if row["action"] != "inspect":
            continue
        batches += int(len(json.loads(row["args"][0]).get("symbols", [])) > 1)
        entries = json.loads(row["reply"]).get("symbols", [])
        count = sum(isinstance(s.get("siblings"), dict) for s in entries)
        references += count
        shared += int(count > 0)
    return dict(calls=len(log) - 2, batches=batches, references=references, shared=shared)


def main() -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    with ExitStack() as stack:
        trial = experiment(stack)
        if command == "prepare":
            prepare(base, json.loads(Path(params[0]).read_text()), TASKS)
        elif command == "blind":
            blind(base, trial)
        elif command == "join":
            for row in join(base, trial):
                log = load(base / str(row["task"]) / row["session"])
                print(wire({**row, **usage(log)}))
        else:
            task, action, *args = params
            print(record(base, command, int(task), action, args, trial))


if __name__ == "__main__":
    main()
