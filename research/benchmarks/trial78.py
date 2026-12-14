"""Fixed blocks testing optional declaration evidence on frozen inspection replies."""

import json
import sys
from contextlib import ExitStack
from pathlib import Path

from research.benchmarks import trial77
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import assign
from research.benchmarks.trial71 import Questions, prepare
from research.navigation.declarations78 import project

NODA = "nodatime-3.2.2"
FV = "FluentValidation-11.11.0"
DURATION = "src/NodaTime/Duration.cs"
INSTANT = "src/NodaTime/Instant.cs"
LOCAL = "src/NodaTime/LocalInstant.cs"
DATE = "src/NodaTime/LocalDate.cs"
TEXT = "src/NodaTime/Text/InstantPatternParser.cs"
LOGGER = "src/Serilog/Core/Logger.cs"
SELECT = "src/FluentValidation/Internal/DefaultValidatorSelector.cs"
STRATEGY = "src/FluentValidation/Internal/ValidationStrategy.cs"

TASKS: Questions = (
    (
        NODA,
        ((DURATION, 1008),),
        "Audit the double Duration.FromSeconds upper range check. Cite the upper-bound argument, "
        "then the MaxDays and MinDays declarations that govern this method. Give both day "
        "initializers and the formula for the last permitted second.",
        ((DURATION, 1014), (DURATION, 80), (DURATION, 81)),
    ),
    (
        "uuid@v1.6.0",
        (("null.go", 80), ("null.go", 101)),
        "Compare NullUUID.MarshalText and MarshalJSON on invalid values. Cite the two invalid "
        "returns in that order and the initializer they share. Is it a variable or a constant, "
        "what bytes initialize it and what error do both return?",
        (("null.go", 85), ("null.go", 106), ("null.go", 14)),
    ),
    (
        NODA,
        ((LOCAL, 209),),
        "How does LocalInstant.ToString render the two out-of-range sentinels? Cite the earlier "
        "sentinel's return and its text declaration, then the later return and declaration. "
        "Give both strings and say whether the date formatter runs in those branches.",
        ((LOCAL, 213), (TEXT, 24), (LOCAL, 217), (TEXT, 25)),
    ),
    (
        "serilog-4.2.0",
        ((LOGGER, 167),),
        "Trace Logger.ForContext(Type). Cite the delegation on a non-null type and the "
        "declaration of the property key. Give the actual key string, the value expression "
        "and what is returned when the type is null.",
        ((LOGGER, 172), ("src/Serilog/Core/Constants.cs", 27)),
    ),
    (
        FV,
        (),
        "Trace DefaultValidatorSelector.CanExecute for a rule with named rule sets. Cite the "
        "membership test and the referenced default name declaration. What is the literal "
        "name, which comparison is used, and are rules with no sets accepted?",
        ((SELECT, 37), ("src/FluentValidation/Internal/RulesetValidatorSelector.cs", 12)),
    ),
    (
        NODA,
        (),
        "Trace LocalDate.FromDateTime(DateTime) from ticks to days. Cite the line applying "
        "the epoch adjustment and the declaration of that adjustment. What helper converts "
        "the ticks, and what number of days is added or subtracted?",
        ((DATE, 239), ("src/NodaTime/NodaConstants.cs", 195)),
    ),
    (
        FV,
        ((STRATEGY, 82),),
        "Check how ValidationStrategy.IncludeAllRuleSets behaves when a list already exists. "
        "Cite the initialization and addition. Is the list replaced and what is returned?",
        ((STRATEGY, 83), (STRATEGY, 84)),
    ),
    (
        NODA,
        ((INSTANT, 623),),
        "Trace Instant.FromUnixTimeSeconds. Cite the range check and return. Which factories "
        "run after the check, in what order and which argument is passed to the first?",
        ((INSTANT, 625), (INSTANT, 626)),
    ),
    trial77.TASKS[3],
    trial77.TASKS[6],
)


def experiment(stack: ExitStack, tasks: Questions = TASKS) -> Trial:
    server = trial77.experiment(stack)

    def reply(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
        raw = server.reply(case, "candidate", task, action, args)
        if arm == "candidate" and action == "inspect":
            return project(Path(case["root"]), raw)
        return raw

    return Trial("abcd", len(tasks), reply, routes_only=True, assign=assign)


def main(tasks: Questions = TASKS) -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    with ExitStack() as stack:
        trial = experiment(stack, tasks)
        if command == "prepare":
            prepare(base, json.loads(Path(params[0]).read_text()), tasks)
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
