"""Release 0.9 cycle 5. Change only the continuation sentence in inspect."""

import json
import sys
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from time import time_ns

from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import assign, gateway
from research.benchmarks.trial71 import Questions, prepare

ORIGINAL = "Pass a src.next continuation token alone for more source."
GUIDE = "Prefer line for a known unseen use and src.next alone for sequential reading."
LOGGER = "src/Serilog/LoggerConfiguration.cs"
ASGI = "_transports/asgi.py"
URL = "_urlparse.py"
V4 = "version4.go"
TASKS: Questions = (
    (
        "click",
        (),
        "An EPIPE report points to Command.main in core.py:1466. Which streams get wrapped, "
        "what exit status follows and which OSError does the wrapper suppress on flush? "
        "Cite the stderr reassignment, exit call and wrapper's errno comparison in order.",
        (("core.py", 1467), ("core.py", 1468), ("utils.py", 530)),
    ),
    (
        "pflag@v1.0.10",
        (),
        "Trace FlagSet.parseLongArg for an existing flag without an equals sign. "
        "How do a nonempty NoOptDefVal and the next argument compete, what happens "
        "when neither is available and what if the callback returns an error? "
        "Cite the default value assignment, slice advance, missing value error construction "
        "and failure call after the callback.",
        (("flag.go", 1019), ("flag.go", 1023), ("flag.go", 1026), ("flag.go", 1035)),
    ),
    (
        "httpx",
        (),
        "Audit the path validation call in urlparse at _urlparse.py:327. "
        "What establishes authority, when does path normalization run and what does the "
        "validator do with a nonempty path lacking a leading slash under an authority? "
        "Cite the authority expression's operand line, normalization call and validator raise.",
        ((URL, 325), (URL, 329), (URL, 433)),
    ),
    (
        "serilog-4.2.0",
        ((LOGGER, 127),),
        "Review CreateLogger near LoggerConfiguration.cs:213. Which minimum level is passed "
        "with and without a level switch, is the switch itself forwarded and which synchronous "
        "cleanup delegate is passed? Cite the conditional argument and cleanup argument.",
        ((LOGGER, 213), (LOGGER, 216)),
    ),
    (
        "httpx",
        ((ASGI, 99),),
        "An ASGI failure trace points at handle_async_request in _transports/asgi.py:175. "
        "When does the exception escape, and otherwise what happens to completion, "
        "a status already sent, and absent status and headers? Cite the bare raise, "
        "status fallback and headers fallback.",
        ((ASGI, 173), (ASGI, 177), (ASGI, 179)),
    ),
    (
        "uuid@v1.6.0",
        ((V4, 39), (V4, 47)),
        "With pooling disabled, trace NewRandom through its reader helper. "
        "Which reader is passed, what is returned on a failed read and do version bits "
        "get assigned on that path? Cite the delegation and the helper's failure return.",
        ((V4, 41), (V4, 51)),
    ),
)


def experiment(stack: ExitStack) -> Trial:
    server = gateway(stack)

    def arm(session: str, task: int) -> str:
        return "A" if assign(session, task) == "rc4" else "C"

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        if action != "show":
            if action not in {"inspect", "orient", "read"}:
                raise ValueError("Unknown evidence request")
            return server.reply(case, "candidate", task, action, args)
        result = json.loads(server.reply(case, "candidate", task, "setup", []))
        (tool,) = (t for t in result["tools"] if t["name"] == "synapse_inspect")
        if tool["description"].count(ORIGINAL) != 1:
            raise ValueError("Unexpected baseline description")
        if group == "C":
            tool["description"] = tool["description"].replace(ORIGINAL, GUIDE)
        if case["handles"]:
            params = wire(dict(symbols=case["handles"]))
            result["initial"] = json.loads(
                server.reply(case, "candidate", task, "inspect", [params])
            )
        return wire(result)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=arm)


def main(tasks: Questions = TASKS, build: Callable[[ExitStack], Trial] = experiment) -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    with ExitStack() as stack:
        trial = build(stack)
        if command == "prepare":
            prepare(base, json.loads(Path(params[0]).read_text()), tasks)
        elif command == "blind":
            blind(base, trial)
        elif command == "join":
            for row in join(base, trial):
                print(wire(row))
        else:
            task, action, *args = params
            started = time_ns()
            response = record(base, command, int(task), action, args, trial)
            with (base / task / f"{command}.time").open("a") as out:
                print(started, time_ns(), file=out)
            print(response)


if __name__ == "__main__":
    main()
