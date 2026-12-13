"""Blinded comparison of targeted and broader first terms for impact questions."""

import json
import sys
from contextlib import ExitStack
from pathlib import Path

from research.benchmarks.trial import wire
from research.benchmarks.trial56 import load
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import assign, prepare
from research.benchmarks.trial69 import experiment as setup

TASKS = (
    (
        "pflag@v1.0.10",
        "boolValue NoOptDefVal BoolVarP Set",
        "A change to implicit boolean flags must preserve explicit false. Cite the FlagSet "
        "registration's assignment of the no-argument value and the setter's parsing call. "
        "What is implicit, and is the parsed value stored before returning an error?",
        (("bool.go", 56), ("bool.go", 21)),
    ),
    (
        "click",
        "Option count add_to_parser process",
        "A change to counting options affects action selection and state updates. Cite the "
        "action assignment in the registration method and the parser's increment. Which "
        "branch precedes count in selection and what are the first two counts from empty state?",
        (("core.py", 3079), ("parser.py", 179)),
    ),
    (
        "uuid@v1.6.0",
        "NullUUID UUID Scan sql.go",
        "Trace SQL scanning of nonempty byte slices through the nullable UUID receiver. Cite "
        "the delegation to the plain UUID, its text fallback and its string parse call. "
        "When are bytes copied directly, and what does the nullable wrapper do on error?",
        (("null.go", 41), ("sql.go", 43), ("sql.go", 27)),
    ),
    (
        "serilog-4.2.0",
        "MinimumLevel ControlledBy LoggerMinimumLevelConfiguration Is",
        "Compare configuring a fixed minimum level with giving control to a level switch. "
        "Cite the two setter delegate invocations in that order. How is a null switch "
        "handled and what do both methods return on success?",
        (
            ("src/Serilog/Configuration/LoggerMinimumLevelConfiguration.cs", 43),
            ("src/Serilog/Configuration/LoggerMinimumLevelConfiguration.cs", 58),
        ),
    ),
    (
        "dotenv",
        "load_dotenv DotEnv set_as_environment_variables override",
        "Trace loading a dotenv file into the process environment. Cite the loader's final "
        "delegation and the assignment to the environment. When is an existing key skipped, "
        "and what happens to None values and to an empty mapping?",
        (("main.py", 429), ("main.py", 108)),
    ),
    (
        "base64-0.22.1",
        "NO_PAD GeneralPurposeConfig with_encode_padding encode_padding",
        "A change to the no-padding preset affects encoding. Cite the preset disabling "
        "padding, the builder assigning the field, then the config trait implementation "
        "reading it. What is the default setting and how does the builder preserve other fields?",
        (
            ("src/engine/general_purpose/mod.rs", 351),
            ("src/engine/general_purpose/mod.rs", 278),
            ("src/engine/general_purpose/mod.rs", 327),
        ),
    ),
)

BROAD = (
    "parseLongArg parseSingleShortArg",
    "parse_args _process_args_for_options",
    "Parse ParseBytes",
    "Logger IsEnabled",
    "parse_stream parse_binding",
    "encode encode_slice",
)


def terms(task: int, arm: str) -> list[str]:
    target = TASKS[task - 1][1].split()
    return target if arm == "target" else target[:2] + BROAD[task - 1].split()


def experiment(stack: ExitStack) -> Trial:
    gateway = setup(stack)

    def arm(session: str, task: int) -> str:
        return "target" if assign(session, task) == "rc4" else "broad"

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        return gateway.reply({**case, "terms": terms(task, group)}, "fixed", task, action, args)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=arm)


def check_first(base: Path, trial: Trial) -> None:
    for task in range(1, trial.count + 1):
        for session in trial.sessions:
            first = load(base / str(task) / session)[1]
            query = {"terms": terms(task, trial.arm(session, task))}
            if first["action"] != "orient" or json.loads(first["args"][0]) != query:
                raise ValueError(f"Changed initial query for {task} {session}")


def main() -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    with ExitStack() as stack:
        trial = experiment(stack)
        if command == "prepare":
            prepare(base, json.loads(Path(params[0]).read_text()), TASKS)
        elif command == "blind":
            check_first(base, trial)
            blind(base, trial)
        elif command == "join":
            for row in join(base, trial):
                print(wire(row))
        else:
            task, action, *args = params
            print(record(base, command, int(task), action, args, trial))


if __name__ == "__main__":
    main()
