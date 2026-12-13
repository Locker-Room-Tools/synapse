"""Compare default orientation with packed and qualified rows on mixed flows."""

from research.benchmarks.lookup64 import TASKS as COLLISIONS
from research.benchmarks.lookup64 import main, response
from research.benchmarks.trial62 import Row, Trial
from research.benchmarks.trial63 import TASKS as FLOWS
from research.benchmarks.trial63 import reply

TASKS = FLOWS + COLLISIONS[1:]


def assign(session: str, task: int) -> str:
    return ("default", "qualified")[("ab".index(session) + task - 1) % 2]


def compare(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
    return (reply if arm == "default" else response)(case, arm, task, action, args)


TRIAL = Trial("ab", len(TASKS), compare, routes_only=True, assign=assign)


if __name__ == "__main__":
    main(TASKS, TRIAL)
