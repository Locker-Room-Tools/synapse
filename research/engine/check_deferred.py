"""Inject failures into the offline deferred-index experiment on a disposable workspace."""

from __future__ import annotations

import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from research.engine import defer_indexes as experiment
from synapse.core.indexing import index_workspace
from synapse.core.watch.worker import WatchWorker
from synapse.core.workspace import DATA_ROOT_ENV_VAR, db_path


def fail_second_index(root: Path) -> None:
    first, *rest = experiment.DEFERRED
    broken = (first, "CREATE INDEX broken ON symbols(unknown_test_column)", *rest)
    with patch.object(experiment, "DEFERRED", broken):
        try:
            experiment.build_deferred(root)
        except sqlite3.OperationalError as error:
            assert "unknown_test_column" in str(error), error
        else:
            raise AssertionError("Expected index creation to fail")


def check_recovery(root: Path) -> None:
    root.mkdir()
    source = root / "example.py"
    original = "def existing() -> None:\n    existing()\n"
    source.write_text(original)
    database = db_path(root)
    temporary = f".{database.stem}.*.tmp*"
    fail_second_index(root)
    assert not database.exists()
    assert not list(database.parent.glob(temporary))

    index_workspace(root, force=True)
    before = experiment.snapshot(database, edited=False)
    source.write_text(original + experiment.EDIT[".py"])
    fail_second_index(root)
    assert not list(database.parent.glob(temporary))
    assert experiment.snapshot(database, edited=False) == before

    replace = os.replace

    publish = False

    def observe_publication(src: Path, dst: Path) -> None:
        if dst != database:
            replace(src, dst)
            return
        experiment.snapshot(src, edited=True)
        with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as reader:
            reader.execute("BEGIN")
            query = "SELECT name FROM symbols ORDER BY name"
            assert reader.execute(query).fetchall() == [("existing",)]
            if not publish:
                raise OSError("injected replacement failure")
            replace(src, dst)
            assert reader.execute(query).fetchall() == [("existing",)]

    with patch.object(os, "replace", observe_publication):
        try:
            experiment.build_deferred(root)
        except OSError as error:
            assert str(error) == "injected replacement failure", error
        else:
            raise AssertionError("Expected database publication to fail")
    assert not list(database.parent.glob(temporary))
    assert experiment.snapshot(database, edited=False) == before

    publish = True
    with patch.object(os, "replace", observe_publication):
        experiment.build_deferred(root)
    after = experiment.snapshot(database, edited=True)
    source.write_text(original)
    batch = WatchWorker(root).apply_batch(reindex_paths=[source.name], remove_paths=[])
    assert batch.indexed_files == 1 and not batch.failed_files, batch
    assert experiment.snapshot(database, edited=False) == before
    source.write_text(original + experiment.EDIT[".py"])
    index_workspace(root, force=True)
    assert experiment.snapshot(database, edited=True) == after


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="synapse-recovery-") as directory:
        scratch = Path(directory).resolve()
        os.environ[DATA_ROOT_ENV_VAR] = str(scratch / "data")
        os.environ["SYNAPSE_NO_IGNORE_BOOTSTRAP"] = "1"
        check_recovery(scratch / "workspace")
    print("Deferred index recovery, watch edit and rebuild parity passed.")
