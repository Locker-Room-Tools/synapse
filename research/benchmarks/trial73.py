"""Hold the first inspection fixed and vary only the verification pair."""

import json
import sys
from contextlib import ExitStack
from pathlib import Path

from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import assign, gateway
from research.benchmarks.trial71 import CORE, MODELS, Questions, prepare

LOG = "src/Serilog/Context/LogContext.cs"
DURATION = "src/NodaTime/Duration.cs"
GO = "version4.go"
DECODE = "src/decode.rs"
STATUS = "_status_codes.py"

# The last two anchors form the verification pair.
TASKS: Questions = (
    (
        "serilog-4.2.0",
        ((LOG, 55), (LOG, 69), (LOG, 175), (LOG, 170), (LOG, 143)),
        "Audit the first LogContext.PushProperty on an absent stack. Cite the helper's assignment "
        "to Enrichers, the bookmark field assignment and the restoration on disposal. "
        "What initializes the stack and does the bookmark retain the state before or after push?",
        ((LOG, 149), (LOG, 172), (LOG, 177)),
    ),
    (
        "nodatime-3.2.2",
        ((DURATION, 1046), (DURATION, 1058), (DURATION, 1105), (DURATION, 1118)),
        "Follow Duration.FromTicks(double) through nanosecond conversion. Cite the scaling call, "
        "the conditional line containing both casts and the BigInteger day remainder assignment. "
        "When is long used, what happens outside that range for a valid value and which exception "
        "does the BigInteger overload throw for an unsupported duration?",
        ((DURATION, 1065), (DURATION, 1109), (DURATION, 1129)),
    ),
    (
        "httpx",
        ((MODELS, 794), (MODELS, 732), (MODELS, 765), (STATUS, 53), (STATUS, 81)),
        "Trace raise_for_status for a 302 with a request attached. Cite its success test, the "
        "numeric success predicate and the numeric error predicate. What are both inclusive "
        "ranges, does is_error hold for 302 and what does raise_for_status do?",
        ((MODELS, 805), (STATUS, 57), (STATUS, 85)),
    ),
    (
        "uuid@v1.6.0",
        ((GO, 39), (GO, 47), (GO, 58)),
        "Compare NewRandom's two branches on a read failure. Cite the unpooled delegation, "
        "the reader's error return and the pool unlock on failure. What does each return, "
        "when is the pool refilled and does the pool position advance on failure?",
        ((GO, 41), (GO, 51), (GO, 64)),
    ),
    (
        "base64-0.22.1",
        ((DECODE, 79), (DECODE, 60), (DECODE, 70)),
        "Trace a converted DecodeError through DecodeSliceError display and error chaining. "
        "Cite the wrapping expression, the display arm for the wrapped error and its source arm. "
        "What prefix does the display add, what source is exposed, and how do display and source "
        "differ for OutputSliceTooSmall?",
        ((DECODE, 80), (DECODE, 62), (DECODE, 72)),
    ),
    (
        "click",
        ((CORE, 879), (CORE, 823), (CORE, 807)),
        "Follow Context.forward to a command callback. Cite the delegation to invoke, the "
        "child context construction and the final callback call. Who wins for a duplicate keyword, "
        "who is the parent and how are arguments preserved for another forward?",
        ((CORE, 896), (CORE, 813), (CORE, 877)),
    ),
)


def experiment(stack: ExitStack) -> Trial:
    server = gateway(stack)

    def arm(session: str, task: int) -> str:
        return "full" if assign(session, task) == "rc4" else "compact"

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        if action != "show":
            return server.reply(case, "candidate", task, action, args)
        result = json.loads(server.reply(case, "candidate", task, "setup", []))
        initial = wire(dict(symbols=case["handles"][:-2]))
        result["initial"] = json.loads(server.reply(case, "candidate", task, "inspect", [initial]))
        return wire(result)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=arm)


def verification(case: Row, arm: str) -> str:
    params: Row = dict(symbols=case["handles"][-2:])
    if arm == "compact":
        params["mode"] = arm
    return wire(params)


def main() -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    with ExitStack() as stack:
        trial = experiment(stack)
        if command == "prepare":
            prepare(base, json.loads(Path(params[0]).read_text()), TASKS)
        elif command == "blind":
            for task in range(1, trial.count + 1):
                group = base / str(task)
                case = json.loads((group / "case").read_text())
                for session in trial.sessions:
                    check = json.loads((group / session).read_text().splitlines()[1])
                    if check["action"] != "inspect" or check["args"] != [
                        verification(case, trial.arm(session, task))
                    ]:
                        raise ValueError("Unexpected verification pair")
            blind(base, trial)
        elif command == "join":
            for row in join(base, trial):
                print(wire(row))
        else:
            task_id, action, *args = params
            if action == "verify":
                case = json.loads((base / task_id / "case").read_text())
                action, args = "inspect", [verification(case, trial.arm(command, int(task_id)))]
            print(record(base, command, int(task_id), action, args, trial))


if __name__ == "__main__":
    main()
