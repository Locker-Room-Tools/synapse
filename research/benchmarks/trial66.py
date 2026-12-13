"""Isolate optional line evidence from the integrated compact mode."""

import json
from pathlib import Path

from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial
from research.benchmarks.trial64 import assign, hint, main, response
from research.navigation.hints65 import classify
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_file_path

TASKS = (
    (
        "serilog-4.2.0",
        "s_bng08OXQsCOxGcNerNtigw",
        "s_c4qVk1A9imRg59gD586_fA",
        "For a scalar property, what is passed to the value formatter and how is "
        "the scalar visitor selected?",
    ),
    (
        "nodatime-3.2.2",
        "s_AP8A4Ql6pZJnGtI7_V5s7A",
        "s_G46YQTzdlYlILdQ_A0_nWg",
        "Which time zone supplies the clock zone and what is converted into the standard offset?",
    ),
    (
        "nodatime-3.2.2",
        "s_wXwKel9fUSwroW-82J44UQ",
        "s_34QUwBI2JArHTGD9iYI_mQ",
        "What restriction is enforced on the DateTime, and which epoch and tick "
        "count feed the final call?",
    ),
    (
        "nodatime-3.2.2",
        "s_mING8HqIcEEwapcijjm0gQ",
        "s_aLw7_6BO9xBEDDyF-CfYQw",
        "Which calendar and year supply the month limit, and what happens if the "
        "numeric month exceeds it?",
    ),
    (
        "nodatime-3.2.2",
        "s_-aFAtvjT99zwHaLaH75Ntw",
        "s_ON2xx4WmWlwOzv9tPmYhAg",
        "How is the day count validated before conversion, and how is the "
        "zero-based day used after GetYear?",
    ),
    (
        "nodatime-3.2.2",
        "s_WGxbENhP17pXAHLQsM8k3A",
        "s_ygxu-PnL-6QG__MPm_UAVw",
        "For a parsed hour of 24, when does the invalid-hour route run, and what "
        "happens to the date otherwise?",
    ),
)


def compare(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
    if action != "show" or args or arm == "full":
        return response(case, arm, task, action, args)
    root = Path(case["root"])
    pair = tuple(s["h"] for s in case["full"]["symbols"])
    raw = inspect_symbols(
        SymbolIndex(db_file_path(root), read_only=True),
        InspectRequest(pair, mode="compact"),
        workspace_root=root,
    )
    page = json.loads(raw)
    if arm == "marked":
        label = classify(root, case["full"])
        site = hint(root, case["full"])
        if not label or label[0] != "supported" or not site:
            raise ValueError("Expected a supported candidate")
        page["candidate"] = site
        if len(wire(page)) > 9600:
            raise ValueError("Candidate does not fit")
    return wire(dict(question=case["question"], status="not-found", evidence=page))


TRIAL = Trial("abc", len(TASKS), compare, routes_only=True, assign=assign)


if __name__ == "__main__":
    main(TASKS, TRIAL)
