"""Voluntary inspection after a miss using the integrated tool description."""

import json
import sys
from pathlib import Path

from research.benchmarks.follow60 import prepare
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial63 import reply
from research.benchmarks.trial65 import assign
from research.benchmarks.trial66 import TASKS
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_file_path
from tests.mcp.test_schema_budget import _default_tools

# Keep one structure question in each solver's choice arm.
ORDER = (1, 2, 4, 5, 3, 6)
PEERS = {
    2: (
        54,
        "Find the other ToZonedClock overload on the same class. Cite its declaration "
        "and the selected overload's call to FromTimeZoneInfo. Which calendar does the "
        "shorter overload supply and where does the selected one get its time zone?",
    ),
    3: (
        19,
        "Which other date conversion extension on the same class accepts any DateTime "
        "kind? Cite that declaration and the selected ToInstant declaration. Name the "
        "delegation for each and state the time-kind requirement of ToInstant.",
    ),
}


def schema(arm: str) -> str:
    tool = next(t for t in _default_tools() if t.name == "synapse_inspect")
    description = tool.description or ""
    if arm == "standard":
        tool.inputSchema["properties"]["mode"]["enum"].remove("compact")
        description = "\n".join(s for s in description.splitlines() if "mode=compact" not in s)
    if arm == "choice":
        description = description.replace(
            "After path misses prefer mode=compact for exactly two endpoints. "
            "Use default for hierarchy.",
            "After a miss, mode=compact on [start,end] skips hierarchy. Omit mode for full detail.",
        )
    return wire(dict(name=tool.name, description=description, inputSchema=tool.inputSchema))


def compare(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
    if action == "show" and not args:
        page = dict(
            question=case["question"],
            endpoints=[[s["n"], s["h"]] for s in case["full"]["symbols"]],
            evidence=case["miss"],
        )
        return wire(page)
    if action == "inspect" and len(args) == 1:
        try:
            params = json.loads(args[0])
            if not isinstance(params, dict) or not isinstance(params.get("symbols"), list):
                raise ValueError("Expected inspection arguments")
            if arm == "standard" and params.get("mode") == "compact":
                raise ValueError("Unknown mode")
            if "token_budget" in params:
                raise ValueError("Unsupported parameter")
            req = InspectRequest(tuple(params.pop("symbols")), **params)
            root = Path(case["root"])
            return inspect_symbols(
                SymbolIndex(db_file_path(root), read_only=True), req, workspace_root=root
            )
        except (ValueError, TypeError) as exc:
            return wire(dict(error=str(exc)))
    if action not in ("orient", "read"):
        return wire(dict(error="Unknown action"))
    return reply(case, "plain", task, action, args)


TRIAL = Trial("ab", len(ORDER), compare, routes_only=True, assign=assign)


def guided(session: str, task: int) -> str:
    return ("choice", "guided")[("ab".index(session) + task - 1) % 2]


GUIDED = Trial("ab", len(ORDER), compare, routes_only=True, assign=guided)


def freeze(base: Path, roots: Path, captures: list[str]) -> None:
    prepare(base, roots, captures, tuple(TASKS[i - 1] for i in ORDER))
    for task, original in enumerate(ORDER, 1):
        p = base / str(task) / "case"
        case = json.loads(p.read_text())
        full = case["full"]
        handles = [s["h"] for s in full["symbols"]]
        miss = compare(
            case, "standard", task, "inspect", [wire(dict(symbols=handles, mode="path"))]
        )
        case["miss"] = json.loads(miss)
        if case["miss"]["status"] != "not-found":
            raise ValueError("Expected a path miss")
        if original in PEERS:
            line, case["question"] = PEERS[original]
            source = full["symbols"][0]
            file = full["files"][source["f"]]
            assert any(r["l"] == line for r in source["class_peers"])
            case["paths"] = [[[[file, line]], [[file, 69 if original == 2 else 28]]]]
        p.write_text(wire(case))


if __name__ == "__main__":
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    trial = GUIDED if base.name == "guided" else TRIAL
    if command == "prepare":
        freeze(base, Path(params[0]), params[1:])
    elif command == "blind":
        blind(base, trial)
    elif command == "join":
        for row in join(base, trial):
            print(wire(row))
    else:
        number, action, *args = params
        if action == "show":
            print(schema(trial.arm(command, int(number))))
        print(record(base, command, int(number), action, args, trial))
