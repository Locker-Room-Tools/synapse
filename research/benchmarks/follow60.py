"""Read-only, logged follow-ups for the local path-miss diagnostic."""

import json
import sys
from collections import Counter
from importlib import import_module
from pathlib import Path
from typing import Any

from research.navigation.fallback59 import encode, project
from research.navigation.orient58 import Entry, exact_page
from synapse.core.index import SymbolIndex, hash_source, symbol_handle
from synapse.core.models import SymbolKind
from synapse.core.navigation import InspectRequest, OrientRequest, inspect_symbols, orient_workspace
from synapse.core.workspace import db_file_path

ARMS = ("full", "both", "start")


type PathTasks = tuple[tuple[str, str, str, str], ...]
type Lookups = tuple[tuple[str, str], ...]

TASKS = (
    (
        "Dapper-HEAD",
        "s_eg-vH0jKMkSBr2awIDC5Aw",
        "s_P6brUw67Ome1Jti8qWHYAw",
        "What happens to database nulls at the destination?",
    ),
    (
        "spf13_cobra",
        "s_REmY4GWEF0YiCiiCrp-KGw",
        "s_zDtOQpvnMW3HEMTtWirQCw",
        "Which validation runs immediately before the final call, and how is its failure handled?",
    ),
    (
        "bytes-1.12.2",
        "s_wmk_U1P-Hy-2GeeY8OLzUA",
        "s_yT8O2qpXnPYEhBqH_fLwpA",
        "What value feeds the final call and where does the intermediate function obtain it?",
    ),
    (
        "scriban-HEAD",
        "s_IQys56ZXHfsM88GyZmF3SQ",
        "s_uOlSVzPEqkw4t2dsnJyHaw",
        "What condition causes cancellation and which exception is raised at the destination?",
    ),
    (
        "go-chi_chi",
        "s_hMH_BX3mNETGf9Qw4igcTQ",
        "s_uT5ELDibIMVK4LDDFbG09Q",
        "In what order does the destination wrap the endpoint in middleware?",
    ),
    (
        "hashbrown-0.17.2",
        "s_YPaS9dwP-hQytSQD9LAV6A",
        "s_PwyMJm-s5D5NYRJ9QfUcsQ",
        "When does the final caller use this resize call rather than its other resize path?",
    ),
)


def initial(full: dict[str, Any], arm: str) -> dict[str, Any]:
    if arm == "full":
        return full
    return project(full, None, {"both": "sources", "start": "balanced"}[arm])


LOOKUPS = (
    (
        "QueryFirstAsync",
        "In SqlMapper, find the non-generic overload with Type and CommandDefinition. "
        "What row mode and generic argument does it delegate with?",
    ),
    (
        "GetFlagCompletionFunc",
        "For Command, what is returned when the requested flag does not exist?",
    ),
    (
        "copy_to_bytes",
        "In Chain's Buf implementation, how are bytes from the second buffer limited "
        "when a copy spans both?",
    ),
    (
        "Write",
        "In ScriptPrinter, which overload handles an AST node and how is loop state "
        "restored on an exception?",
    ),
    (
        "Handler",
        "In Middlewares (not a router), what is returned and what is passed to the chain builder?",
    ),
    (
        "insert",
        "In HashMap (not an entry or raw table), how does a duplicate key affect the "
        "stored key and value?",
    ),
)


def lookup(index: SymbolIndex, root: Path, arm: str, task: int, lookups: Lookups = LOOKUPS) -> str:
    name, question = lookups[task - 1]
    if arm == "normal":
        raw = orient_workspace(index, OrientRequest((name,)), workspace_root=root)
    else:
        with index.read_session() as reads:
            matches = [
                m
                for m in reads.get_definition(name)
                if m.name == name and m.kind != SymbolKind.IMPORT
            ]
            owners = reads.get_symbols_by_ids(
                sorted({m.container_id for m in matches if m.container_id})
            )
        rows: list[Entry] = []
        for m in matches:
            parent = owners.get(m.container_id or "")
            rows.append(
                (symbol_handle(m.id), m.start_line, parent.name[:48] if parent else "", m.file_path)
            )
        rows.sort(key=lambda r: (r[1], r[0]))
        raw = exact_page({("", name): rows}, (("", name),))
    return encode(dict(name=name, question=question, evidence=json.loads(raw)))


def request(case: dict[str, Any], arm: str, action: str, args: list[str]) -> str:
    if action == "show" and not args:
        return encode(dict(question=case["question"], evidence=initial(case["full"], arm)))
    root = Path(case["root"]).resolve(strict=True)
    index = SymbolIndex(db_file_path(root), read_only=True)
    if action == "inspect" and len(args) in (1, 2):
        line = int(args[1]) if len(args) == 2 else None
        return inspect_symbols(index, InspectRequest((args[0],), line=line), workspace_root=root)
    if action == "orient" and 1 <= len(args) <= 8:
        return orient_workspace(index, OrientRequest(tuple(args)), workspace_root=root)
    if action == "read" and len(args) == 3:
        name, first, count = args
        start, size = int(first), int(count)
        if start < 1 or not 1 <= size <= 60:
            raise ValueError("use a 1-based line and 1 to 60 lines")
        with index.read_session() as reads:
            digest = reads.content_hashes_by_path([name]).get(name)
            if not digest:
                raise ValueError("choose a visible indexed file")
        path = (root / name).resolve(strict=True)
        if not path.is_relative_to(root):
            raise ValueError("outside project")
        raw = path.read_bytes()
        if hash_source(raw) != digest:
            raise ValueError("file changed since indexing")
        lines = (
            raw.decode("utf-8").replace("\r\n", "\n").removesuffix("\n").split("\n") if raw else []
        )
        return encode(
            dict(
                file=name, first=start, total=len(lines), lines=lines[start - 1 : start - 1 + size]
            )
        )
    raise ValueError("unknown request")


def prepare(base: Path, roots: Path, fixtures: list[str], tasks: PathTasks = TASKS) -> None:
    """Bind the frozen questions to private indexes, rejecting changed replies."""
    by_project = json.loads(roots.read_text())
    selected = {(project, start, end): i for i, (project, start, end, _) in enumerate(tasks, 1)}
    cases = {}
    for fixture in fixtures:
        with Path(fixture).open() as stream:
            for row in map(json.loads, stream):
                key = (row["project"], *row["handles"])
                if key not in selected:
                    continue
                task = selected[key]
                root = Path(by_project[row["project"]]).resolve(strict=True)
                index = SymbolIndex(db_file_path(root), read_only=True)
                req = InspectRequest(tuple(row["handles"]))
                if task in cases or inspect_symbols(index, req, workspace_root=root) != row["full"]:
                    raise ValueError("Duplicate or changed fixture")
                cases[task] = dict(
                    root=str(root),
                    full=json.loads(row["full"]),
                    question=tasks[task - 1][-1],
                    paths=row["routes"],
                )
    if len(cases) != len(tasks):
        raise ValueError("Missing fixture")
    base.mkdir()
    for task, case in cases.items():
        folder = base / str(task)
        folder.mkdir()
        (folder / "case").write_text(encode(case))


def assignment(session: str, task: int) -> str:
    if session in ("a", "b"):
        return ("full", "both")[(task - 1 + int(session == "b")) % 2]
    if session in ("p", "q"):
        return ("normal", "exact")[(task - 1 + int(session == "q")) % 2]
    return ARMS[(task - 1 + ("x", "y", "z").index(session)) % 3]


def summarize(
    base: Path, count: int = len(TASKS), sessions: str = "xyzpq"
) -> dict[str, Counter[str]]:
    tokenize = import_module("tiktoken").get_encoding("o200k_base").encode_ordinary
    totals: dict[str, Counter[str]] = {}
    for task in range(1, count + 1):
        for session in sessions:
            arm = assignment(session, task)
            counter = totals.setdefault(arm, Counter())
            log = (base / str(task) / session).read_text().splitlines()
            if not 1 <= len(log) <= 7:
                raise ValueError("Missing or excessive requests")
            for pos, row in enumerate(map(json.loads, log)):
                if row["arm"] != arm or (row["action"] == "show") != (pos == 0):
                    raise ValueError("Misaligned session")
                counter[row["action"]] += 1
                counter["errors"] += int("error" in json.loads(row["reply"]))
                counter["initial_tokens" if pos == 0 else "followup_tokens"] += len(
                    tokenize(row["reply"])
                )
    return totals


def main(tasks: PathTasks = TASKS, lookups: Lookups = LOOKUPS, sessions: str = "xyzpq") -> None:
    if len(tasks) != len(lookups):
        raise ValueError("Each project needs one path and one lookup task")
    base, session, *params = sys.argv[1:]
    if session == "prepare":
        prepare(Path(base), Path(params[0]), params[1:], tasks)
        return
    if session == "summarize":
        print(encode(summarize(Path(base), len(tasks), sessions)))
        return
    task, action, *args = params
    if session not in tuple(sessions) or task not in {str(n) for n in range(1, len(tasks) + 1)}:
        raise ValueError("unknown task or session")
    directory = Path(base) / task
    case = json.loads((directory / "case").read_text())
    arm = assignment(session, int(task))
    try:
        if action == "show" and arm in ("normal", "exact"):
            root = Path(case["root"])
            result = lookup(
                SymbolIndex(db_file_path(root), read_only=True), root, arm, int(task), lookups
            )
        else:
            result = request(case, arm, action, args)
    except (ValueError, OSError) as exc:
        result = encode(dict(error=str(exc)))
    with (directory / session).open("a") as log:
        print(encode(dict(arm=arm, action=action, args=args, reply=result)), file=log)
    print(result)


if __name__ == "__main__":
    main()
