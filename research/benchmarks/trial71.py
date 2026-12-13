"""Start each solver with a real structural inspection and the assigned schemas."""

import json
import sqlite3
import sys
from contextlib import ExitStack, closing
from pathlib import Path

from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial, blind, join, record
from research.benchmarks.trial68 import assign, gateway
from synapse.core.workspace import db_file_path

CORE = "core.py"
PARSER = "parser.py"
MODELS = "_models.py"
CLIENT = "_client.py"
ENGINE = "src/engine/mod.rs"
INSTANT = "src/NodaTime/Instant.cs"

TASKS = (
    (
        "click",
        ((CORE, 706), (CORE, 699)),
        "For find_root, follow its sixth listed sibling (count from one). Cite find_root's "
        "parent advance and the sibling's declaration. How does traversal stop and what "
        "does that sibling return for a string reason versus a boolean?",
        ((CORE, 703), (CORE, 104)),
    ),
    (
        "httpx",
        ((CLIENT, 224), (MODELS, 202), (MODELS, 205)),
        "Audit Headers.values and its fifth listed sibling (count from one). Cite the line "
        "combining repeated values then the sibling declaration. How are repeats separated? "
        "Which encoding does the sibling use by default for strings and how does it handle bytes?",
        ((MODELS, 211), (MODELS, 74)),
    ),
    (
        "base64-0.22.1",
        ((ENGINE, 97), (ENGINE, 133)),
        "For encode_string, cite its sink creation then the declaration start as listed "
        "for its eighth sibling (count from one, use the indexed start including docs). "
        "Name the sink and both fields of that sibling. What does the optional field mean?",
        ((ENGINE, 160), (ENGINE, 462)),
    ),
    (
        "dotenv",
        (("main.py", 112), ("main.py", 91)),
        "Trace DotEnv.parse into its fourth listed sibling (count from one). Cite the "
        "invocation and the sibling's warning call. When does it warn, does it still yield "
        "the mapping, and which keys does parse filter out?",
        (("main.py", 93), ("main.py", 35)),
    ),
    (
        "click",
        ((CORE, 600), (PARSER, 390), (PARSER, 363)),
        "For _match_long_opt cite its option.process call and then the call to the prefix "
        "splitter inside its fourth listed sibling (count from one). What does the sibling "
        "do without a normalizer, and what happens to the prefix with one?",
        ((PARSER, 388), (PARSER, 123)),
    ),
    (
        "httpx",
        ((CLIENT, 234), (MODELS, 231), (CLIENT, 231)),
        "In the last selected symbol trust_env, cite its return and the declaration of its "
        "sixth listed sibling (count from one). What field is returned? Which three parts "
        "does the sibling compare, and how are missing HTTP and HTTPS ports treated?",
        ((CLIENT, 232), (CLIENT, 83)),
    ),
    (
        "uuid@v1.6.0",
        (("uuid.go", 176), ("uuid.go", 166)),
        "Compare FromBytes and MustParse. Cite their underlying unmarshal and parse calls "
        "in that order. How do they propagate failure and which package is listed as "
        "MustParse's first sibling?",
        (("uuid.go", 177), ("uuid.go", 167)),
    ),
    (
        "nodatime-3.2.2",
        ((INSTANT, 239),),
        "Trace PlusTicks to the validation in FromUntrustedDuration. Cite the call then "
        "the throw. Which day value and bounds are compared, and what exception is raised?",
        ((INSTANT, 240), (INSTANT, 131)),
    ),
)


type Sites = tuple[tuple[str, int], ...]
type Questions = tuple[tuple[str, Sites, str, Sites], ...]


def prepare(base: Path, roots: dict[str, str], tasks: Questions = TASKS) -> None:
    base.mkdir(mode=0o700)
    for task, (project, anchors, question, sites) in enumerate(tasks, 1):
        root = Path(roots[project]).resolve(strict=True)
        db = db_file_path(root)
        handles = []
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            for file, line in anchors:
                ((handle,),) = conn.execute(
                    "SELECT handle FROM symbols WHERE file_path=? AND start_line=?", (file, line)
                )
                handles.append(handle)
        for file, line in sites:
            assert (root / file).read_text().splitlines()[line - 1].strip()
        folder = base / str(task)
        folder.mkdir()
        (folder / "case").write_text(
            wire(
                dict(
                    root=str(root), question=question, handles=handles, paths=[[[s] for s in sites]]
                )
            )
        )


def experiment(stack: ExitStack) -> Trial:
    server = gateway(stack)

    def arm(session: str, task: int) -> str:
        return "rc5" if assign(session, task) == "rc4" else "shared"

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        source = "rc4" if group == "rc5" else "candidate"
        if action != "show":
            return server.reply(case, source, task, action, args)
        result = json.loads(server.reply(case, source, task, "setup", []))
        params = wire(dict(symbols=case["handles"], focus="structure"))
        result["evidence"] = json.loads(server.reply(case, source, task, "inspect", [params]))
        return wire(result)

    return Trial("abcd", len(TASKS), reply, routes_only=True, assign=arm)


def main() -> None:
    folder, command, *params = sys.argv[1:]
    base = Path(folder)
    with ExitStack() as stack:
        trial = experiment(stack)
        if command == "prepare":
            prepare(base, json.loads(Path(params[0]).read_text()))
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
