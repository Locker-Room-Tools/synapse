"""Measure voluntary retrieval after an actual bounded path miss."""

import json
import sys
from pathlib import Path

from research.benchmarks.follow60 import prepare
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial63 import reply
from research.benchmarks.trial64 import TASKS as OLD
from research.benchmarks.trial64 import response as fallback
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_file_path

TASKS = (
    OLD[0],
    (
        "go-chi_chi",
        "s_upuJUZVCWoCrRkqse8_gwQ",
        "s_j3HCp64ZujqMKdbjtSCq6Q",
        "Audit the search only. Which limits were hit, how many nodes were visited "
        "and can the result exclude a route? Submit empty sites.",
    ),
    (
        "Dapper-HEAD",
        "s_lsMfDmiS-ikxW0646tw9qw",
        "s_oWKm_PGsSgQwUF9tRSt2Bg",
        "Trace the overload taking an array of types. When are deserializers regenerated, "
        "and which condition controls the query cache write?",
    ),
    OLD[2],
    (
        "scriban-HEAD",
        "s_jx0uvq3aXa9EQ0igrGLhdg",
        "s_gXS9lwjf83_qhCsErtTC7Q",
        "Audit the search only. Which edge resolutions were allowed, which limits "
        "were hit and is the search exhaustive? Submit empty sites.",
    ),
    OLD[1],
)
AUDITS = {2, 5}


def response(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
    if action == "show" and not args:
        return wire(
            dict(
                question=case["question"],
                endpoints=[[s["n"], s["h"]] for s in case["full"]["symbols"]],
                evidence=case["miss"],
                options=["full", "compact"] if arm == "choice" else ["full"],
            )
        )
    if action == "compact" and not args and arm == "choice":
        return wire(json.loads(fallback(case, "marked", task, "show", []))["evidence"])
    if action == "full" and not args:
        return wire(case["full"])
    return reply(case, "plain", task, action, args)


def assign(session: str, task: int) -> str:
    return ("standard", "choice")[("ab".index(session) + task - 1) % 2]


TRIAL = Trial("ab", len(TASKS), response, routes_only=True, assign=assign)


def freeze(base: Path, roots: Path, captures: list[str]) -> None:
    prepare(base, roots, captures, TASKS)
    for task in range(1, len(TASKS) + 1):
        path = base / str(task) / "case"
        case = json.loads(path.read_text())
        root = Path(case["root"])
        handles = tuple(s["h"] for s in case["full"]["symbols"])
        raw = inspect_symbols(
            SymbolIndex(db_file_path(root), read_only=True),
            InspectRequest(handles, mode="path"),
            workspace_root=root,
        )
        case["miss"] = json.loads(raw)
        if case["miss"]["status"] != "not-found":
            raise ValueError("Expected a path miss")
        if task in AUDITS:
            case["paths"] = [[]]
        path.write_text(wire(case))


def main() -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    if command == "prepare":
        freeze(base, Path(params[0]), params[1:])
    elif command == "blind":
        blind(base, TRIAL)
    elif command == "join":
        for row in join(base, TRIAL):
            print(wire(row))
    else:
        task, action, *args = params
        print(record(base, command, int(task), action, args, TRIAL))


if __name__ == "__main__":
    main()
