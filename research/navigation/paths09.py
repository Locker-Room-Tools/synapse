"""Run cycle 52 routes on private copies of the structural and filtered graphs."""

import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from research.navigation.flows52 import replay
from research.navigation.flows53 import CompilerGraph
from research.navigation.rust09 import Facts, corpus, functions
from synapse.core.workspace import db_path


def apply(db: sqlite3.Connection, facts: Facts, arm: str) -> int:
    if arm == "structural":
        return 0
    if arm == "scip":
        db.execute("""UPDATE relations SET resolution='unresolved'
                      WHERE usage_kind='invocation' AND resolution IN ('exact','scoped')""")
    conflicts = 0
    for caller, target in facts.values():
        trusted = (
            caller["resolution"] in ("exact", "scoped") and caller["usage_kind"] == "invocation"
        )
        if arm in ("union", "functions") and trusted:
            conflicts += caller["to_symbol_id"] != target["id"]
            continue
        db.execute(
            """UPDATE relations SET to_symbol_id=?, to_file_path=?, resolution='scoped',
               usage_kind='invocation', confidence='medium' WHERE id=?""",
            (target["id"], target["file_path"], caller["rid"]),
        )
    db.commit()
    return conflicts


def main(base: Path) -> None:
    with (base / "routes.jsonl").open("w") as out:
        for name, root, facts, _ in corpus(base):
            graph = CompilerGraph()
            (sites,) = [p for p in (base / "scip", base / "hold") if (p / f"{name}.sites").exists()]
            graph.load(root, sites / f"{name}.sites", "rust")
            original = db_path(root)
            for arm in ("structural", "scip", "union", "functions"):
                with TemporaryDirectory() as temp, patch.dict(os.environ, SYNAPSE_DATA_DIR=temp):
                    path = db_path(root)
                    assert path != original and path.is_relative_to(Path(temp).resolve())
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with (
                        closing(sqlite3.connect(original.as_uri() + "?mode=ro", uri=True)) as src,
                        closing(sqlite3.connect(path)) as db,
                    ):
                        src.backup(db)
                        conflicts = apply(
                            db, functions(root, facts) if arm == "functions" else facts, arm
                        )
                    with patch("research.navigation.flows52.index_workspace") as frozen:
                        frozen.return_value.failed_files = 0
                        started = perf_counter()
                        rows = replay(root, graph.graph, None, identify=graph.identify)
                        elapsed = perf_counter() - started
                    print(
                        json.dumps(
                            dict(
                                crate=name, arm=arm, seconds=elapsed, conflicts=conflicts, rows=rows
                            )
                        ),
                        file=out,
                        flush=True,
                    )
                    print(name, arm, len(rows), conflicts, round(elapsed, 2), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
