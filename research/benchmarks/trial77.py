"""Fixed paired comparison of voluntary two- and three-symbol compact inspection."""

import json
import sys
from contextlib import ExitStack
from pathlib import Path

from research.benchmarks import trial71, trial75
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import assign, gateway
from research.benchmarks.trial71 import Questions, prepare

V4 = "version4.go"
COUNT = "count.go"
MODELS = "_models.py"
TASKS: Questions = (
    (
        "uuid@v1.6.0",
        ((V4, 39), (V4, 47), (V4, 58)),
        "Compare NewRandom's two paths. Cite the dispatch to the pool and each version byte "
        "assignment, reader first. Which bytes and bit patterns set version and variant? "
        "How far does the pool advance per UUID, and is the version set before or after unlocking?",
        ((V4, 43), (V4, 53), (V4, 73)),
    ),
    (
        "pflag@v1.0.10",
        ((COUNT, 8), (COUNT, 13), (COUNT, 30)),
        "Compare initialization, Set and countConv. Cite the write through the "
        "constructor pointer, "
        "the parser call in Set and the converter's parser call. How does Set handle +1? "
        "For a malformed explicit number, does Set still assign its parser result, "
        "and what does countConv return on failure?",
        ((COUNT, 9), (COUNT, 19), (COUNT, 31)),
    ),
    (
        "httpx",
        ((MODELS, 739), ("_status_codes.py", 60), (MODELS, 772)),
        "Compare Response.is_redirect with has_redirect_location. Cite the response delegation, "
        "the numeric status check and the header check. Which numeric range counts as a redirect "
        "and exactly which codes and header qualify for a redirect location?",
        ((MODELS, 748), ("_status_codes.py", 64), (MODELS, 791)),
    ),
    ("click", (("core.py", 785), ("core.py", 655), ("core.py", 662)), *trial75.TASKS[0][2:]),
    trial71.TASKS[4],
    trial71.TASKS[5],
    *(
        (root, (), question, sites)
        for root, _, question, sites in (trial75.TASKS[i] for i in (3, 5, 7, 2))
    ),
)


def experiment(stack: ExitStack) -> Trial:
    server = gateway(stack)

    def reply(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
        if action != "show":
            return server.reply(case, arm, task, action, args)
        result = json.loads(server.reply(case, arm, task, "setup", []))
        if case["handles"]:
            result["handles"] = case["handles"]
        return wire(result)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=assign)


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
