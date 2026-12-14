"""Fixed paired comparison of compact guidance on fixed and free starts."""

import json
import sys
from contextlib import ExitStack
from pathlib import Path

from research.benchmarks import trial74, trial75
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import assign, gateway
from research.benchmarks.trial71 import Questions, prepare

ORIGINAL = trial74.HINT.replace("source and", "source\nand")
HINT = (
    "For exactly two symbols use mode=compact without focus to verify source and relations\n"
    "or after a path miss. Use default for hierarchy or siblings."
)
FREE = (1, 3, 4, 7)
TASKS: Questions = trial74.TASKS + tuple(
    (root, (), question, sites) for root, _, question, sites in (trial75.TASKS[i] for i in FREE)
)


def experiment(stack: ExitStack) -> Trial:
    fixed = trial74.experiment(stack)
    server = gateway(stack)

    def arm(session: str, task: int) -> str:
        return "base" if assign(session, task) == "rc4" else "hint"

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        if action != "show":
            return server.reply(case, "rc4", task, action, args)
        if case["handles"]:
            raw = fixed.reply(case, "base", task, "show", [])
        else:
            raw = server.reply(case, "rc4", task, "setup", [])
        if group == "base":
            return raw
        result = json.loads(raw)
        (tool,) = (t for t in result["tools"] if t["name"] == "synapse_inspect")
        if tool["description"].count(ORIGINAL) != 1:
            raise ValueError("Unexpected baseline description")
        tool["description"] = tool["description"].replace(ORIGINAL, HINT)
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
