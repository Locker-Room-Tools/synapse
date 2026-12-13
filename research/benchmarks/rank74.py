"""Blind overload navigation on real MCP servers with identical starting terms."""

import json
import sys
from contextlib import ExitStack
from pathlib import Path

from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import Questions, gateway, prepare
from research.benchmarks.trial73 import DURATION, LOG

NODA = "nodatime-3.2.2"
FV = "FluentValidation-11.11.0"
FV_EXT = "src/FluentValidation/DefaultValidatorExtensions.cs"
VALIDATORS = "src/FluentValidation/Validators/"
STACK = "src/Serilog/Context/EnricherStack.cs"
CALENDAR = "src/NodaTime/Calendars/YearMonthDayCalculator.cs"
COMPETING = "TicksPerDay NanosecondsPerTick TickArithmetic FromNanoseconds"

TASKS: Questions = (
    (
        NODA,
        "Duration.FromSeconds Duration.cs " + COMPETING,
        "Compare Duration.FromSeconds(long) and (double). Cite the integer constructor call, "
        "the double range check and the double conversion call. What unit multiplier is used, "
        "what is the inclusive upper bound for seconds and which overload calls FromNanoseconds?",
        ((DURATION, 1001), (DURATION, 1010), (DURATION, 1015)),
    ),
    (
        FV,
        "DefaultValidatorExtensions.LessThan DefaultValidatorExtensions.cs NotNull "
        "NotEmpty CascadeMode Validate",
        "Trace LessThan with a constant comparison value for nonnullable and nullable "
        "property builders. "
        "Cite both validator installations in that order and the actual CompareTo test. "
        "Which extra constraint applies to the nullable overload, and what happens for equality "
        "or a null comparison target inside the validator?",
        ((FV_EXT, 517), (FV_EXT, 533), (VALIDATORS + "LessThanValidator.cs", 42)),
    ),
    (
        "serilog-4.2.0",
        "LogContext.Push LogContext.cs PushProperty ContextStackBookmark "
        "PropertyEnricher EnricherStack",
        "Compare single and array LogContext.Push through stack iteration. Cite the single push "
        "assignment, the array loop's push and the iterator's assignment to its current item. "
        "In which order are array elements pushed, which appears first during enumeration "
        "and how many bookmarks are made per array call?",
        ((LOG, 76), (LOG, 99), (STACK, 72)),
    ),
    (
        NODA,
        "YearMonthDayCalculator.GetYearMonthDay YearMonthDayCalculator.cs " + COMPETING,
        "Audit the day boundaries of two conversions. Cite the days-since-epoch overload's "
        "delegation to the year/day overload, the decimal Duration.FromNanoseconds negative-day "
        "branch expression and its nanoOfDay assignment. How is zero-based day translated, "
        "and for exactly minus one nanosecond what day and nanosecond-of-day result?",
        ((CALENDAR, 158), (DURATION, 1165), (DURATION, 1167)),
    ),
    (
        FV,
        "DefaultValidatorExtensions.Matches DefaultValidatorExtensions.cs NotNull "
        "NotEmpty CascadeMode Validate RegularExpressionValidator",
        "Trace the string-pattern and Regex-instance Matches overloads without options "
        "to validation. "
        "Cite their validator installations in that order and the message argument on "
        "a failed match. "
        "How does IsValid treat a null value, a null resulting regex and a non-null "
        "regex mismatch?",
        ((FV_EXT, 171), (FV_EXT, 216), (VALIDATORS + "RegularExpressionValidator.cs", 67)),
    ),
    (
        NODA,
        "NodaTime.Duration.FromNanoseconds LocalTime.FromNanosecondsSinceMidnight "
        "Duration.cs LocalTime.cs NanosecondsPerDay",
        "Compare decimal Duration.FromNanoseconds with LocalTime.FromNanosecondsSinceMidnight. "
        "Cite the decimal overload's range exception, the LocalTime out-of-range condition and its "
        "constructor call. What exception is thrown by Duration, and does LocalTime accept zero, "
        "negative one or exactly a full day in nanoseconds?",
        ((DURATION, 1160), ("src/NodaTime/LocalTime.cs", 273), ("src/NodaTime/LocalTime.cs", 277)),
    ),
)


def experiment(stack: ExitStack) -> Trial:
    server = gateway(stack)

    def reply(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
        if action != "show":
            return server.reply(case, arm, task, action, args)
        # Keep the independent compact-mode wording trial out of this comparison.
        setup = json.loads(server.reply(case, "rc4", task, "setup", []))
        params = wire(dict(terms=case["terms"]))
        setup["terms"] = case["terms"]
        setup["evidence"] = json.loads(server.reply(case, arm, task, "orient", [params]))
        return wire(setup)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=server.assign)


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
