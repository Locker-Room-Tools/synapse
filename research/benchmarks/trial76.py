"""Randomized paired comparison of compact guidance on fixed and free starts."""

import json
import sys
from contextlib import ExitStack
from itertools import combinations, product
from pathlib import Path
from random import Random

from research.benchmarks import trial74, trial75
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import gateway
from research.benchmarks.trial71 import Questions, prepare

SEED = 190031524343923
ORIGINAL = trial74.HINT.replace("source and", "source\nand")
HINT = (
    "For exactly two symbols use mode=compact without focus to verify source and relations\n"
    "or after a path miss. Use default for hierarchy or siblings."
)
FREE = (1, 3, 4, 7)
TASKS: Questions = trial74.TASKS + tuple(
    (root, (), question, sites) for root, _, question, sites in (trial75.TASKS[i] for i in FREE)
)


FAMILIES = (range(1, 7), range(7, 9), range(9, len(TASKS) + 1))
BLOCKS = (("a", "b"), ("c", "d"))


def schedule(seed: int) -> dict[str, list[tuple[int, str]]]:
    """Pair order within a block and balance treatment within each task family."""
    rng = Random(seed)
    plan = {}
    for pair in BLOCKS:
        order = list(range(1, len(TASKS) + 1))
        rng.shuffle(order)
        selected = set()
        for family in FAMILIES:
            selected.update(rng.sample(family, len(family) // 2))
        for session in pair:
            plan[session] = [
                (i, "hint" if (i in selected) == (session == pair[0]) else "base") for i in order
            ]
    return plan


def randomization_test(rows: list[Row]) -> tuple[int, int, int]:
    """Two-sided visible token test conditional on the two task orders."""
    costs = {(r["session"], r["task"]): r["requests"] + r["replies"] + r["answer"] for r in rows}
    if len(costs) != len(rows) or len(costs) != 4 * len(TASKS):
        raise ValueError("Expected one observation per task and session")
    observed = sum(costs[r["session"], r["task"]] * (1 if r["arm"] == "hint" else -1) for r in rows)
    deltas = []
    for left, right in BLOCKS:
        for family in FAMILIES:
            gaps = [costs[left, i] - costs[right, i] for i in family]
            deltas.append(
                [2 * sum(group) - sum(gaps) for group in combinations(gaps, len(gaps) // 2)]
            )
    extreme = total = 0
    for sample in product(*deltas):
        total += 1
        extreme += abs(sum(sample)) >= abs(observed)
    return observed, extreme, total


def experiment(stack: ExitStack) -> Trial:
    plan = schedule(SEED)
    fixed = trial74.experiment(stack)
    server = gateway(stack)

    def arm(session: str, task: int) -> str:
        return dict(plan[session])[task]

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
        elif command == "stats":
            delta, extreme, total = randomization_test(join(base, trial))
            print(wire(dict(delta=delta, extreme=extreme, total=total, p=extreme / total)))
        elif command == "join":
            for row in join(base, trial):
                print(wire(row))
        else:
            position, action, *args = params
            if not 1 <= int(position) <= trial.count:
                raise ValueError("Unknown task position")
            task, _ = schedule(SEED)[command][int(position) - 1]
            print(record(base, command, task, action, args, trial))


if __name__ == "__main__":
    main()
