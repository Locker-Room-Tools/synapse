"""Measure free queries with cycle 73 and the combined cycle 74 changes."""

import json
import sys
from contextlib import ExitStack
from pathlib import Path

from research.benchmarks import rank74, trial69, trial72
from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import Questions, assign, gateway, prepare

TASKS: Questions = tuple(
    (root, "", question, sites)
    for root, _, question, sites in (
        *trial72.TASKS[:6],
        trial69.TASKS[2],
        rank74.TASKS[0],
        rank74.TASKS[1],
        rank74.TASKS[3],
    )
)


def experiment(stack: ExitStack) -> Trial:
    server = gateway(stack)

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        return server.reply(case, group, task, "setup" if action == "show" else action, args)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=assign)


def usage(log: list[Row]) -> dict[str, int]:
    if len(log) < 3 or log[1]["action"] != "orient":
        raise ValueError("Missing first orientation")
    return dict(
        calls=len(log) - 2,
        retries=sum(row["action"] == "orient" for row in log[2:-1]),
        compact=sum(
            json.loads(row["args"][0]).get("mode") == "compact"
            for row in log[1:-1]
            if row["action"] == "inspect"
        ),
    )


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
