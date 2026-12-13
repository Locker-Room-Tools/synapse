"""Private three-way comparison after an unsuccessful two-endpoint path query."""

import json
import sys
from collections.abc import Callable
from pathlib import Path

from research.benchmarks.follow60 import PathTasks, initial, prepare
from research.benchmarks.follow61 import TASKS as OLD
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial63 import reply as follow
from synapse.core.index import SymbolIndex, read_verified_source_window
from synapse.core.languages import is_call_usage
from synapse.core.models import Symbol
from synapse.core.navigation import InspectRequest, inspect_symbols
from synapse.core.workspace import db_file_path

TASKS = (
    OLD[1],
    (
        "Dapper-HEAD",
        "s_Rv658etJNsGA5XuhUK7MeA",
        "s_R_80i4sRDqe4rC9BDsq2nQ",
        "For the data record handler, what goes into parameter.Value for empty and "
        "nonempty sequences, and does configuration run for an empty sequence?",
    ),
    (
        "MediatR-HEAD",
        "s_JNvAVt1DKoE3jjAhP5-GPg",
        "s_vbDGtHz6q2Bb5zQ9sw-8xg",
        "In post-processor registration, what happens to duplicate interface matches "
        "on return from the core, and what happens if there are no matches?",
    ),
)


def excerpt(root: Path, owner: Symbol, digest: str, line: int) -> str | None:
    if not owner.start_line <= line <= owner.end_line:
        return None
    window = read_verified_source_window(
        root, owner, start_line=line, max_lines=1, content_hash=digest
    ).slice
    if not window or window.start_line != line or not window.text.strip() or len(window.text) > 240:
        return None
    return f"{line}|{window.text.strip()}"


def hint(
    root: Path, full: Row, *, observe: Callable[[Symbol, str, bool], None] | None = None
) -> Row | None:
    """Match one candidate by name. Never promote it to a resolved graph edge."""
    start, end = full["symbols"]
    names = {g[1].split(".")[-1].split("::")[-1] for g in start.get("callees", []) if g[1]}
    if not names:
        return None
    with SymbolIndex(db_file_path(root), read_only=True).read_session() as reads:
        for handle, name, _, _, sites, *_ in end.get("callers", [])[:3]:
            if not handle or not name:
                continue
            if name in names:
                owner = reads.get_symbols_by_handles([handle]).get(handle)
                _, line, res, conf, use = sites[0]
            else:
                rows, _ = reads.unresolved_references_by_name(name, limit=12)
                ids = [r.from_symbol_id for r in rows if r.from_symbol_id]
                symbols = reads.get_symbols_by_ids(ids) if ids else {}
                matches = [
                    (symbols[r.from_symbol_id], r)
                    for r in rows
                    if r.from_symbol_id
                    and r.from_symbol_id in symbols
                    and symbols[r.from_symbol_id].name in names
                    and is_call_usage(symbols[r.from_symbol_id].language, r.usage_kind)
                ]
                if len(matches) != 1:
                    continue
                owner, edge = matches[0]
                line, res, conf, use = (
                    edge.start_line,
                    edge.resolution,
                    edge.confidence,
                    edge.usage_kind,
                )
            if not owner or not line or not is_call_usage(owner.language, use):
                continue
            digest = reads.content_hashes_by_path([owner.file_path]).get(owner.file_path)
            if digest and (text := excerpt(root, owner, digest, line)):
                if observe is not None:
                    observe(owner, name, name in names)
                return dict(
                    basis="name-only", file=owner.file_path, src=text, res=res, conf=conf, use=use
                )
    return None


def response(case: Row, arm: str, task: int, action: str, args: list[str]) -> str:
    if action == "show" and not args:
        full = case["full"]
        data = initial(full, "full" if arm == "full" else "both")
        if arm == "marked" and (site := hint(Path(case["root"]), full)):
            labeled = dict(data, candidate=site)
            if len(wire(labeled)) <= 9600:
                data = labeled
        return wire(dict(question=case["question"], status="not-found", evidence=data))
    if action == "full" and not args:
        return wire(case["full"])
    return follow(case, "plain", task, action, args)


def assign(session: str, task: int) -> str:
    return ("full", "compact", "marked")[("abc".index(session) + task - 1) % 3]


TRIAL = Trial("abc", len(TASKS), response, routes_only=True, assign=assign)


def main(tasks: PathTasks = TASKS, trial: Trial = TRIAL) -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    if command == "prepare":
        prepare(base, Path(params[0]), params[1:], tasks)
        for task in range(1, len(tasks) + 1):
            case = json.loads((base / str(task) / "case").read_text())
            root = Path(case["root"])
            handles = tuple(s["h"] for s in case["full"]["symbols"])
            raw = inspect_symbols(
                SymbolIndex(db_file_path(root), read_only=True),
                InspectRequest(handles, mode="path"),
                workspace_root=root,
            )
            if json.loads(raw)["status"] != "not-found":
                raise ValueError("Expected a path miss")
    elif command == "blind":
        blind(base, trial)
    elif command == "join":
        for row in join(base, trial):
            print(wire(row))
    else:
        number, action, *args = params
        print(record(base, command, int(number), action, args, trial))


if __name__ == "__main__":
    main()
