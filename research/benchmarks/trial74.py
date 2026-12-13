"""Measure voluntary compact follow-ups by changing one sentence in the schema."""

import json
import sys
from contextlib import ExitStack
from pathlib import Path

from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import assign, gateway
from research.benchmarks.trial71 import CLIENT, MODELS, PARSER, Questions, prepare
from research.benchmarks.trial71 import TASKS as STRUCTURE
from research.benchmarks.trial73 import TASKS as PAIRS

ORIGINAL = (
    "After path misses prefer mode=compact for exactly two endpoints. Use default for hierarchy."
)
HINT = (
    "Prefer mode=compact for exactly two known symbols after a path miss or to verify source "
    "and relations. Use default for hierarchy or siblings."
)
TASKS: Questions = PAIRS + (
    (
        "click",
        ((PARSER, 390), *STRUCTURE[0][1]),
        "Use the structure view. " + STRUCTURE[0][2],
        STRUCTURE[0][3],
    ),
    (
        "httpx",
        ((MODELS, 231), (CLIENT, 234), (CLIENT, 231)),
        "Use the structure view. " + STRUCTURE[5][2],
        STRUCTURE[5][3],
    ),
)


def experiment(stack: ExitStack) -> Trial:
    server = gateway(stack)

    def arm(session: str, task: int) -> str:
        return "base" if assign(session, task) == "rc4" else "hint"

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        if action != "show":
            return server.reply(case, "rc4", task, action, args)
        result = json.loads(server.reply(case, "rc4", task, "setup", []))
        if group == "hint":
            (tool,) = (t for t in result["tools"] if t["name"] == "synapse_inspect")
            if tool["description"].count(ORIGINAL) != 1:
                raise ValueError("Unexpected baseline description")
            tool["description"] = tool["description"].replace(ORIGINAL, HINT)
        initial = wire(dict(symbols=case["handles"][:-2]))
        result["initial"] = json.loads(server.reply(case, "rc4", task, "inspect", [initial]))
        result["follow_up_handles"] = case["handles"][-2:]
        return wire(result)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=arm)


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
                print(wire(row))
        else:
            task, action, *args = params
            print(record(base, command, int(task), action, args, trial))


if __name__ == "__main__":
    main()
