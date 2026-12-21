"""Blinded four-question Rust route diagnostic on two frozen index copies."""

import json
import os
import sqlite3
from contextlib import ExitStack, closing
from pathlib import Path
from unittest.mock import patch

from research.benchmarks import guidance05
from research.benchmarks.trial import wire
from research.benchmarks.trial62 import Row, Trial
from research.benchmarks.trial68 import assign, gateway
from research.benchmarks.trial71 import Questions
from research.navigation.paths09 import apply
from research.navigation.rust09 import corpus, functions
from synapse.core.workspace import db_path

SEARCH = "src/memmem/searcher.rs"
BUF = "src/buf/buf_mut.rs"
TASKS: Questions = (
    (
        "matchit",
        (("src/router.rs", 26), ("src/escape.rs", 38)),
        "Trace Router::insert to UnescapedRoute::splice. Name the shortest static route "
        "and cite one call site per hop in order.",
        (("src/router.rs", 40), ("src/tree.rs", 56), ("src/tree.rs", 703)),
    ),
    (
        "base64",
        (("src/write/encoder_string_writer.rs", 63), ("src/write/encoder.rs", 140)),
        "Trace EncoderStringWriter::into_inner to EncoderWriter::write_final_leftovers. "
        "Name the shortest static route and cite one call site per hop in order.",
        (("src/write/encoder_string_writer.rs", 69), ("src/write/encoder.rs", 133)),
    ),
    (
        "bytes",
        ((BUF, 651), ("src/buf/uninit_slice.rs", 144)),
        "Trace BufMut::put_u64 to UninitSlice::as_mut_ptr. Name the shortest static "
        "route and cite one call site per hop in order.",
        ((BUF, 671), (BUF, 258), ("src/buf/uninit_slice.rs", 140)),
    ),
    (
        "memchr",
        (("src/memmem/mod.rs", 674), (SEARCH, 981)),
        "For aarch64-apple-darwin trace FinderBuilder::build_forward_with_ranker to "
        "do_packed_search. Name the shortest static route and the SIMD backend on "
        "that route. Cite one call site per hop in order for this target.",
        (("src/memmem/mod.rs", 689), (SEARCH, 135)),
    ),
)


def prepare_indexes(base: Path) -> None:
    roots = {}
    folder = base / "paired"
    folder.mkdir()
    for name, root, facts, _ in corpus(base):
        if name not in {q[0] for q in TASKS}:
            continue
        roots[name] = str(root)
        original = db_path(root)
        for arm in ("structural", "functions"):
            with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(folder / arm)):
                path = db_path(root)
                assert path.is_relative_to(folder / arm) and path != original
                path.parent.mkdir(parents=True, exist_ok=True)
                with (
                    closing(sqlite3.connect(original.as_uri() + "?mode=ro", uri=True)) as src,
                    closing(sqlite3.connect(path)) as db,
                ):
                    src.backup(db)
                    conflicts = apply(db, functions(root, facts), arm)
                    assert not conflicts
    (folder / "roots.json").write_text(json.dumps(roots))


def experiment(stack: ExitStack) -> Trial:
    workers = {key: gateway(stack) for key in ("structural", "functions")}
    folder = Path(os.environ["NATIVE09_INDEXES"]).resolve(strict=True)

    def arm(session: str, task: int) -> str:
        return "structural" if assign(session, task) == "rc4" else "functions"

    def reply(case: Row, group: str, task: int, action: str, args: list[str]) -> str:
        with patch.dict(os.environ, SYNAPSE_DATA_DIR=str(folder / group)):
            worker = workers[group]
            if action == "show":
                setup = json.loads(worker.reply(case, "candidate", task, "setup", []))
                return wire(setup | {"handles": case["handles"]})
            if action not in {"orient", "inspect", "read"}:
                raise ValueError("Unknown evidence request")
            return worker.reply(case, "candidate", task, action, args)

    return Trial("ab", len(TASKS), reply, routes_only=True, assign=arm)


if __name__ == "__main__":
    guidance05.main(TASKS, experiment)
