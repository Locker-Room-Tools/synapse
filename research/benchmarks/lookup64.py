"""Blind comparison of compact rows with and without same-file qualification."""

import json
import sys
from pathlib import Path

from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial63 import TASKS as OLD
from research.benchmarks.trial63 import Flow, instructions, prepare, project, reply
from research.navigation.replay63 import annotate
from synapse.core.index import SymbolIndex
from synapse.core.workspace import db_file_path

TASKS: tuple[Flow, ...] = (
    OLD[3],
    (
        "go-chi_chi",
        "RequestLogger NewWrapResponseWriter Flush wrap_writer.go",
        "For HTTP/1 in RequestLogger, cite where the response writer gets wrapped and "
        "where httpFancyWriter.Flush delegates. Which three interfaces select this "
        "wrapper and what receives the flush?",
        ("middleware/logger.go", 44, 48),
        ("middleware/wrap_writer.go", 198, 199),
    ),
    (
        "base64-0.22.1",
        "write_to_delegate consume encoder.rs encoder_string_writer.rs",
        "For base64 encoding into a String, cite the write call in write_to_delegate "
        "and the actual append in String's StrConsumer implementation. Which bytes "
        "are handed to the delegate and how does String retain the supplied text?",
        ("src/write/encoder.rs", 170, 184),
        ("src/write/encoder_string_writer.rs", 107, 108),
    ),
    (
        "bytes-1.12.2",
        "advance Chain buf_impl.rs chain.rs",
        "For Chain with a second buffer of type &[u8], cite the advance call on b "
        "and the assignment that consumes that slice. When a nonempty first buffer "
        "is exhausted mid-request, how is the residual determined, and what happens "
        "if the second buffer is too short?",
        ("src/buf/chain.rs", 147, 162),
        ("src/buf/buf_impl.rs", 2906, 2915),
    ),
)


def qualify(root: Path, raw: str, packed: str) -> str:
    page = json.loads(raw)
    handles = [r["h"] for r in page.get("matches", []) + page.get("weak", [])]
    if not handles or raw == packed:
        return packed
    with SymbolIndex(db_file_path(root), read_only=True).read_session() as reads:
        names = {
            h: s.qualified_name
            for h, s in reads.get_symbols_by_handles(handles).items()
            if s.qualified_name
        }
    return annotate(packed, names, len(raw))


def response(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
    if action == "show" and not args:
        raw = case["orient"]
    elif action == "orient":
        raw = reply(case, "plain", task, action, args)
    else:
        return reply(case, "plain", task, action, args)
    packed = project(raw, "compact", "orient")
    if arm == "qualified":
        packed = qualify(Path(case["root"]), raw, packed)
    if action == "show":
        return wire(
            dict(question=case["question"], args=case["orient_args"], evidence=json.loads(packed))
        )
    return packed


def assign(session: str, task: int) -> str:
    return ("compact", "qualified")[("ab".index(session) + task - 1) % 2]


TRIAL = Trial("ab", len(TASKS), response, routes_only=True, assign=assign)


def main(tasks: tuple[Flow, ...] = TASKS, trial: Trial = TRIAL) -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    if command == "prepare":
        prepare(base, json.loads(Path(params[0]).read_text()), tasks)
    elif command == "blind":
        blind(base, trial)
    elif command == "join":
        for row in join(base, trial):
            print(wire(row))
    else:
        task, action, *args = params
        if action == "show":
            print(
                instructions("default" if trial.arm(command, int(task)) == "default" else "compact")
            )
            if trial.arm(command, int(task)) == "qualified":
                print("Optional q gives the qualified name of a same-file duplicate.")
        print(record(base, command, int(task), action, args, trial))


if __name__ == "__main__":
    main()
