"""Cross-file tasks with real tool descriptions and fixed, read-only indexes."""

import inspect
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from research.benchmarks.follow60 import request
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, numbered, record
from research.navigation.orient62 import compact
from synapse.core.index import SymbolIndex
from synapse.core.navigation import InspectRequest, estimate_tokens, inspect_symbols
from synapse.core.workspace import db_file_path
from synapse.mcp.instructions import SERVER_INSTRUCTIONS
from synapse.mcp.tools import synapse_inspect, synapse_orient

# Each witness is (file, declaration start, decisive expression line).
TASKS = (
    (
        "gin-gonic_gin",
        "handle addRoute routergroup.go gin.go",
        "Trace RouterGroup.handle to Engine.addRoute. Cite the engine call and the "
        "subsequent node insertion call. How is a missing method tree initialized and "
        "retained?",
        ("routergroup.go", 110, 113),
        ("gin.go", 387, 400),
    ),
    (
        "httpdate-1.0.3",
        "parse_http_date from_str lib.rs date.rs",
        "Trace parse_http_date into HttpDate parsing. Cite the generic parse call and the "
        "first date format attempt. What happens to non-ASCII input and in what order are "
        "formats tried?",
        ("src/lib.rs", 48, 54),
        ("src/date.rs", 164, 169),
    ),
    (
        "prometheus_client_golang",
        "GetMetricWithLabelValues CounterVec counter.go vec.go",
        "Trace CounterVec.GetMetricWithLabelValues to MetricVec. Cite the delegation and the "
        "hash call. How are values transformed before hashing and what reaches the counter "
        "caller on hash failure?",
        ("prometheus/counter.go", 265, 266),
        ("prometheus/vec.go", 278, 280),
    ),
    (
        "ascii-1.1.0",
        "from_ascii as_ascii_str ascii_string.rs ascii_str.rs",
        "Trace AsciiString::from_ascii through the [u8] implementation. Cite the validation "
        "call and the line computing the invalid offset. How is the offset computed and what "
        "happens to ownership on failure?",
        ("src/ascii_string.rs", 137, 154),
        ("src/ascii_str.rs", 1093, 1100),
    ),
    (
        "pflag",
        "GetString getFlagType string.go flag.go",
        "Trace FlagSet.GetString into getFlagType. Cite the delegation and the lookup call. "
        "What distinguishes missing and wrong-type flags and what string does the caller "
        "receive for each?",
        ("string.go", 26, 27),
        ("flag.go", 402, 403),
    ),
    (
        "gin-gonic_gin",
        "calculateAbsolutePath joinPaths routergroup.go utils.go",
        "Trace RouterGroup.calculateAbsolutePath to joinPaths. Cite the delegation and the "
        "path.Join call. How do empty and trailing-slash relative paths affect the result?",
        ("routergroup.go", 286, 287),
        ("utils.go", 136, 141),
    ),
)


def project(raw: str, arm: str, action: str) -> str:
    if arm == "compact" and action == "orient":
        result = compact(raw)
    elif arm == "numbered" and action == "inspect":
        result = numbered(raw)
    else:
        return raw
    if result == raw:
        return raw
    page = json.loads(result)
    budget = page["budget"]
    budget["estimated_tokens"] = 0
    budget["estimated_tokens"] = estimate_tokens(wire(page))
    final = wire(page)
    return final if len(final) <= budget["budget_tokens"] * 4 else raw


def instructions(arm: str) -> str:
    orient = inspect.getdoc(synapse_orient) or ""
    if arm == "compact":
        orient += (
            "\nWhen match_fields is present, decode matches and weak rows in that order. "
            "Null and missing trailing fields are absent."
        )
    return "\n".join((SERVER_INSTRUCTIONS, orient, inspect.getdoc(synapse_inspect) or ""))


def reply(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
    try:
        if action == "show" and not args:
            kind = "inspect" if arm in ("plain", "numbered") else "orient"
            raw = project(case[kind], arm, kind)
            return wire(
                dict(question=case["question"], args=case[kind + "_args"], evidence=json.loads(raw))
            )
        if action == "inspect" and 2 <= len(args) <= 3 and all(a.startswith("s_") for a in args):
            root = Path(case["root"])
            raw = inspect_symbols(
                SymbolIndex(db_file_path(root), read_only=True),
                InspectRequest(tuple(args)),
                workspace_root=root,
            )
        else:
            raw = request(case, "full", action, args)
        return project(raw, arm, action)
    except (OSError, ValueError) as exc:
        return wire(dict(error=str(exc)))


TRIAL = Trial("abcd", len(TASKS), reply, routes_only=True)


type Witness = tuple[str, int, int]
type Flow = tuple[str, str, str, Witness, Witness]


def prepare(base: Path, roots: dict[str, str], tasks: tuple[Flow, ...] = TASKS) -> None:
    base.mkdir(mode=0o700)
    for i, (project_name, terms, question, *sites) in enumerate(tasks, 1):
        root = Path(roots[project_name])
        handles = []
        with closing(sqlite3.connect(f"{db_file_path(root).as_uri()}?mode=ro", uri=True)) as db:
            for file, start, _ in sites:
                [(handle,)] = db.execute(
                    "SELECT handle FROM symbols WHERE file_path=? "
                    "AND start_line=? AND kind IN ('function','method')",
                    (file, start),
                )
                handles.append(handle)
        case: Row = dict(
            root=str(root),
            question=question,
            paths=[[[[f, line]] for f, _, line in sites]],
            orient_args=terms.split(),
            inspect_args=handles,
        )
        case["orient"] = request(case, "full", "orient", terms.split())
        case["inspect"] = reply(case, "plain", i, "inspect", handles)
        page = json.loads(case["inspect"])
        for (f, _, line), sym in zip(sites, page["symbols"], strict=True):
            lo, hi = sym["src"]["lines"]
            if page["files"][sym["f"]] != f or not lo <= line <= hi:
                raise ValueError(f"Missing witness for {project_name} at {line}")
        folder = base / str(i)
        folder.mkdir()
        (folder / "case").write_text(wire(case))


def main() -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    if command == "prepare":
        prepare(base, json.loads(Path(params[0]).read_text()))
    elif command == "blind":
        blind(base, TRIAL)
    elif command == "join":
        for row in join(base, TRIAL):
            print(wire(row))
    else:
        task, action, *args = params
        if action == "show":
            print(instructions(TRIAL.arm(command, int(task))))
        print(record(base, command, int(task), action, args, TRIAL))


if __name__ == "__main__":
    main()
